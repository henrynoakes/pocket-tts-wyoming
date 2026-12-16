"""Single-model CPU inference with cooperative cancellation."""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event


def pcm16(chunk) -> bytes:
    """Convert every mono sample with a fixed scale, including partial frames."""
    samples = chunk.detach().float().numpy().reshape(-1)
    return (samples * 32768).round().clip(-32768, 32767).astype("<i2").tobytes()


class Engine:
    def __init__(self, model, voices: list[str], frames_after_eos: int | None = None):
        self.model = model
        self.rate = model.sample_rate
        self.states = {name: model.get_state_for_audio_prompt(name) for name in voices}
        self.frames_after_eos = frames_after_eos
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inference")
        self._lock = asyncio.Lock()

    @classmethod
    def load(
        cls,
        language: str,
        voices: list[str],
        threads: int = 1,
        frames_after_eos: int | None = None,
        **options,
    ):
        # Keep model imports out of lightweight health checks.
        import torch
        from pocket_tts import TTSModel

        torch.set_num_threads(threads)
        model = TTSModel.load_model(language=language, **options)
        return cls(model, voices, frames_after_eos)

    def close(self):
        self._worker.shutdown()

    async def speak(self, voice: str, text: str, send: Callable[[bytes], Awaitable[None]]):
        # Queue one sentence at a time so idle clients never reserve the model.
        async with self._lock:
            loop = asyncio.get_running_loop()
            stop = Event()

            def frames():
                for chunk in self.model.generate_audio_stream(
                    self.states[voice],
                    text,
                    frames_after_eos=self.frames_after_eos,
                    copy_state=True,
                    stop=stop,
                ):
                    if not stop.is_set() and chunk.numel():
                        yield pcm16(chunk)

            stream = frames()
            try:
                # Pull only when the preceding write drained. No extra PCM backlog.
                while (
                    data := await loop.run_in_executor(self._worker, next, stream, None)
                ) is not None:
                    await send(data)
            finally:
                stop.set()
                # A cancelled await cannot interrupt a running next(). Schedule
                # cleanup on that same worker so Pocket's decoder finishes before
                # another request touches the model.
                await loop.run_in_executor(self._worker, deque, stream, 0)
