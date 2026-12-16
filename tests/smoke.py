"""Exercise a running test server with the official client. No model imports."""

import argparse
import asyncio
from time import monotonic

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.tts import (
    Synthesize,
    SynthesizeChunk,
    SynthesizeStart,
    SynthesizeStop,
    SynthesizeStopped,
)

from pocket_tts_wyoming.server import health


async def smoke(host, port):
    assert await health(host, port)
    for stream in (False, True):
        async with asyncio.timeout(45), AsyncTcpClient(host, port) as client:
            start = monotonic()
            prefix = "Welcome home. "
            suffix = "The year was 1944."
            if stream:
                await client.write_event(SynthesizeStart().event())
                await client.write_event(SynthesizeChunk(prefix).event())
            else:
                await client.write_event(Synthesize(prefix + suffix).event())
            event = await client.read_event()
            assert event and AudioStart.is_type(event.type), event
            samples = 0
            first = None
            while True:
                event = await client.read_event()
                if AudioStop.is_type(event.type):
                    break
                assert AudioChunk.is_type(event.type), event
                frame = AudioChunk.from_event(event)
                assert (frame.rate, frame.width, frame.channels) == (24000, 2, 1)
                samples += len(frame.audio) // 2
                if first is None and any(frame.audio):
                    first = monotonic() - start
                    if stream:
                        await asyncio.sleep(0.2)
                        await client.write_event(SynthesizeChunk(suffix).event())
                        await client.write_event(Synthesize(prefix + suffix).event())
                        await client.write_event(SynthesizeStop().event())
            assert first is not None and samples > 0
            if stream:
                assert SynthesizeStopped.is_type((await client.read_event()).type)
            print(f"{stream=}, first PCM {first:.3f}s, {samples} samples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=10200)
    args = parser.parse_args()
    asyncio.run(smoke(args.host, args.port))
