"""Real CPU inference and Wyoming loopback regression. Run as python -m tests.regression."""

import asyncio
import json
import resource
import wave
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.tts import (
    Synthesize,
    SynthesizeChunk,
    SynthesizeStart,
    SynthesizeStop,
    SynthesizeStopped,
)

from pocket_tts_wyoming.engine import Engine
from pocket_tts_wyoming.server import Handler, Service
from pocket_tts_wyoming.text import normalize

OUT = Path("artifacts")
PARTS = [
    "The years were 10",
    "95, 10",
    "99, 11",
    "87, 19",
    "44 and 19",
    "40. ",
    "On 194",
    "4-06-",
    "06, it was 19.",
    "5 degrees.",
]
LINES = ["".join(PARTS[:6]).strip(), "".join(PARTS[6:])]
PROMPTS = [normalize(s) for s in LINES]
SEED = 431


def save(name, data, rate):
    assert data and any(data)
    with wave.open(str(OUT / (name + ".wav")), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes(data)


async def request(port, streaming, rate):
    async with AsyncTcpClient("127.0.0.1", port) as client:
        start = monotonic()
        last = None

        async def write():
            nonlocal last
            if not streaming:
                await client.write_event(Synthesize("".join(PARTS)).event())
                return
            await client.write_event(SynthesizeStart().event())
            for index, part in enumerate(PARTS):
                if index:
                    await asyncio.sleep(0.20)
                if index == len(PARTS) - 1:
                    last = monotonic() - start
                await client.write_event(SynthesizeChunk(part).event())
            await client.write_event(Synthesize("".join(PARTS)).event())
            await client.write_event(SynthesizeStop().event())

        frames = []
        first = None
        async with asyncio.timeout(90), asyncio.TaskGroup() as tasks:
            tasks.create_task(write())
            event = await client.read_event()
            assert AudioStart.is_type(event.type), event
            while True:
                event = await client.read_event()
                if AudioStop.is_type(event.type):
                    break
                assert AudioChunk.is_type(event.type), event
                chunk = AudioChunk.from_event(event)
                assert (chunk.rate, chunk.width, chunk.channels) == (rate, 2, 1)
                if first is None and any(chunk.audio):
                    first = monotonic() - start
                frames.append(chunk.audio)
            if streaming:
                assert SynthesizeStopped.is_type((await client.read_event()).type)
        elapsed = monotonic() - start
        pcm = b"".join(frames)
        duration = len(pcm) / (2 * rate)
        assert first is not None
        if streaming:
            assert first < last, (first, last)
        return pcm, {
            "first_pcm_s": first,
            "last_text_s": last,
            "elapsed_s": elapsed,
            "audio_s": duration,
            "chunks": len(frames),
            "rtf": elapsed / duration,
            "speed_x": duration / elapsed,
        }


async def main():
    OUT.mkdir(exist_ok=True)
    start = monotonic()
    engine = Engine.load("english", ["alba"])
    report = {"load_s": monotonic() - start, "seed": SEED, "prompts": PROMPTS}
    service = Service(engine, "english", tail_ms=0)

    async def serve(reader, writer):
        await Handler(service, reader, writer).run()

    try:
        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            outputs = []
            for name in ("standard", "streaming"):
                torch.manual_seed(SEED)
                pcm, report[name] = await request(port, name == "streaming", engine.rate)
                save(name, pcm, engine.rate)
                print(name, report[name], flush=True)
                outputs.append(pcm)
        report["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        # Independent non-streaming API and conversion, with identical voice and seed.
        for name, lines in (("direct-raw", LINES), ("direct-normalized", PROMPTS)):
            torch.manual_seed(SEED)
            start = monotonic()
            audio = torch.cat(
                [engine.model.generate_audio(engine.states["alba"], line) for line in lines]
            )
            data = audio.mul(32768).round().clamp(-32768, 32767).short().numpy().tobytes()
            save(name, data, engine.rate)
            report[name] = {
                "elapsed_s": monotonic() - start,
                "audio_s": len(data) / (2 * engine.rate),
            }
        report["identical_normalized_pcm"] = all(pcm == data for pcm in outputs)
        # Independent inference runs can round to adjacent 16-bit values.
        # Never pad, resample or align the results to make this check pass.
        reference = np.frombuffer(data, dtype="<i2").astype(np.int32)
        for name, pcm in zip(("standard", "streaming"), outputs, strict=True):
            actual = np.frombuffer(pcm, dtype="<i2")
            assert actual.shape == reference.shape, (name, actual.shape, reference.shape)
            delta = np.abs(reference - actual)
            report[name]["samples"] = int(actual.size)
            report[name]["changed_samples"] = int(np.count_nonzero(delta))
            report[name]["max_delta_lsb"] = int(delta.max())
        summary = json.dumps(report, indent=2)
        (OUT / "results.json").write_text(summary + "\n")
        print(summary)
        for name in ("standard", "streaming"):
            assert report[name]["max_delta_lsb"] <= 1, "Compare the recordings in artifacts/"
    finally:
        engine.close()


if __name__ == "__main__":
    asyncio.run(main())
