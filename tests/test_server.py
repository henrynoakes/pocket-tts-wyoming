import asyncio
import unittest

from wyoming.audio import AudioChunk
from wyoming.client import AsyncTcpClient
from wyoming.info import Describe, Info
from wyoming.tts import (
    Synthesize,
    SynthesizeChunk,
    SynthesizeStart,
    SynthesizeStop,
    SynthesizeVoice,
)

from pocket_tts_wyoming.engine import Engine
from pocket_tts_wyoming.server import Handler, Service, health
from tests.test_engine import Model


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.model = Model()
        engine = Engine(self.model, ["a", "b"])
        self.addCleanup(engine.close)
        self.service = Service(engine, "english", tail_ms=10)
        self.server = await asyncio.start_server(self.connect, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.addAsyncCleanup(self.shutdown)
        self.client = await self.open()

    async def connect(self, reader, writer):
        await Handler(self.service, reader, writer).run()

    async def open(self):
        return await self.enterAsyncContext(AsyncTcpClient("127.0.0.1", self.port))

    async def shutdown(self):
        self.server.close()
        await self.server.wait_closed()
        async with asyncio.timeout(2):
            while self.service.active:
                await asyncio.sleep(0.005)

    async def read(self, kind):
        async with asyncio.timeout(2):
            event = await self.client.read_event()
        self.assertIsNotNone(event)
        self.assertEqual(event.type, kind)
        return event

    async def test_standard_and_reuse(self):
        self.assertTrue(await health("127.0.0.1", self.port))
        await self.client.write_event(Describe().event())
        tts = Info.from_event(await self.read("info")).tts[0]
        self.assertTrue(tts.supports_synthesize_streaming)
        self.assertEqual([v.name for v in tts.voices], ["a", "b"])
        for _ in range(2):
            await self.client.write_event(
                Synthesize("One. Two.", SynthesizeVoice(name="b")).event()
            )
            await self.read("audio-start")
            for length in [8, 2, 8, 2, 480]:
                chunk = AudioChunk.from_event(await self.read("audio-chunk"))
                self.assertEqual(
                    (chunk.rate, chunk.width, chunk.channels, len(chunk.audio)),
                    (24000, 2, 1, length),
                )
            await self.read("audio-stop")
        self.assertEqual(self.model.events[0], ("begin", "b", "One."))

    async def test_ha_replay_and_fragmentation(self):
        parts = ["In 10", "95 it was 1", "9.", "5°C. ", "On 194", "4-0", "6-06"]
        await self.client.write_event(SynthesizeStart(SynthesizeVoice(language="en-GB")).event())
        for part in parts[:4]:
            await self.client.write_event(SynthesizeChunk(part).event())
            await asyncio.sleep(0.01)
        # Deliberately withhold all remaining text until actual PCM arrives.
        await self.read("audio-start")
        self.assertTrue((await self.read("audio-chunk")).payload)
        for part in parts[4:]:
            await self.client.write_event(SynthesizeChunk(part).event())
            await asyncio.sleep(0.01)
        await self.client.write_event(Synthesize("".join(parts)).event())
        await self.client.write_event(SynthesizeStop().event())
        for _ in range(4):
            await self.read("audio-chunk")
        await self.read("audio-stop")
        await self.read("synthesize-stopped")
        self.assertEqual(
            [e[2] for e in self.model.events if e[0] == "begin"],
            [
                "In ten ninety five it was nineteen point five degrees Celsius.",
                "On the sixth of June nineteen forty four",
            ],
        )

    async def test_empty_and_invalid(self):
        await self.client.write_event(SynthesizeStart().event())
        await self.client.write_event(SynthesizeStop().event())
        for kind in ["audio-start", "audio-stop", "synthesize-stopped"]:
            await self.read(kind)
        await self.client.write_event(SynthesizeChunk("oops").event())
        await self.read("error")

    async def test_reject_unknown_voice(self):
        await self.client.write_event(Synthesize("hello", SynthesizeVoice(name="/tmp/x")).event())
        await self.read("error")
        self.assertFalse(self.model.events)

    async def test_oversize_wyoming_body(self):
        # A peer closing with unread data can produce a TCP reset or EOF.
        try:
            async with asyncio.timeout(2), AsyncTcpClient("127.0.0.1", self.port) as client:
                await client.write_event(Synthesize("a" * 140000).event())
                self.assertIsNone(await client.read_event())
        except ConnectionResetError:
            pass
        self.assertFalse(self.model.events)

    async def test_limit_across_fragments(self):
        await self.client.write_event(SynthesizeStart().event())
        for _ in range(3):
            await self.client.write_event(SynthesizeChunk("a" * 3000).event())
        await self.read("error")
        self.assertFalse(self.model.events)

    async def test_engine_error(self):
        with self.assertLogs("pocket_tts_wyoming.server", level="ERROR"):
            await self.client.write_event(Synthesize("fail").event())
            await self.read("error")

    async def test_disconnect_and_waiting_client(self):
        other = AsyncTcpClient("127.0.0.1", self.port)
        async with other:
            await other.write_event(Synthesize("wait").event())
            self.assertTrue(await asyncio.to_thread(self.model.started.wait, 1))
            self.assertTrue(await health("127.0.0.1", self.port))
            await self.client.write_event(Synthesize("next").event())
            await asyncio.sleep(0.02)
            self.assertEqual(len(self.model.events), 1)
        async with asyncio.timeout(1):
            await self.read("audio-start")
            for _ in range(3):
                await self.read("audio-chunk")
            await self.read("audio-stop")
        self.assertEqual(self.model.events[1], ("end", "a", "wait"))
