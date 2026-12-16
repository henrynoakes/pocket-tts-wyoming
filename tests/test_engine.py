import asyncio
import struct
import threading
import unittest

import torch

from pocket_tts_wyoming.engine import Engine


class Model:
    sample_rate = 24000

    def __init__(self):
        self.prompts = []
        self.events = []
        self.started = threading.Event()

    def get_state_for_audio_prompt(self, name):
        self.prompts.append(name)
        return name

    def generate_audio_stream(self, state, text, *, frames_after_eos, copy_state, stop):
        assert copy_state
        self.events.append(("begin", state, text))
        try:
            if text == "wait":
                self.started.set()
                assert stop.wait(2)
                return
            if text == "fail":
                raise RuntimeError("model error")
            yield torch.tensor([-1.1, 0.0, 0.5, 1.2])
            self.events.append("tail")
            yield torch.tensor([0.25])
        finally:
            self.events.append(("end", state, text))


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.model = Model()
        self.engine = Engine(self.model, ["a", "b"])
        self.addCleanup(self.engine.close)
        self.output = []

    async def send(self, data):
        self.output.append(data)

    async def test_complete_pcm(self):
        async def check(data):
            if not self.output:
                self.assertNotIn("tail", self.model.events)
            await self.send(data)

        await self.engine.speak("a", "first", check)
        self.assertEqual(self.output, [struct.pack("<4h", -32768, 0, 16384, 32767), b"\x00 "])
        await self.engine.speak("a", "again", self.send)
        self.assertEqual(self.model.prompts, ["a", "b"])

    async def test_cancel_during_blocked_pull(self):
        one = asyncio.create_task(self.engine.speak("a", "wait", self.send))
        self.assertTrue(await asyncio.to_thread(self.model.started.wait, 1))
        two = asyncio.create_task(self.engine.speak("b", "second", self.send))
        await asyncio.sleep(0.01)
        self.assertEqual(len(self.model.events), 1)
        one.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await one
        await two
        self.assertEqual(self.model.events[1:3], [("end", "a", "wait"), ("begin", "b", "second")])

    async def test_cleanup_after_failure(self):
        async def broken(data):
            raise BrokenPipeError

        with self.assertRaises(BrokenPipeError):
            await self.engine.speak("a", "lost", broken)
        self.assertEqual(self.model.events[-1], ("end", "a", "lost"))
        with self.assertRaisesRegex(RuntimeError, "model error"):
            await self.engine.speak("b", "fail", self.send)
        await self.engine.speak("a", "works", self.send)
        self.assertEqual(len(self.output), 2)
