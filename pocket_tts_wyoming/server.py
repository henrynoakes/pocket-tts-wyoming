"""One independent input reader and ordered audio writer per Wyoming client."""

import asyncio
import logging
from importlib.metadata import version
from time import monotonic

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.error import Error
from wyoming.event import Event
from wyoming.info import Attribution, Describe, Info, TtsProgram, TtsVoice
from wyoming.server import AsyncEventHandler
from wyoming.tts import (
    Synthesize,
    SynthesizeChunk,
    SynthesizeStart,
    SynthesizeStop,
    SynthesizeStopped,
)

from .engine import Engine
from .text import Sentences, normalize

_LOG = logging.getLogger(__name__)
LANGUAGES = {
    "english": ("en", "alba"),
    "french": ("fr", "estelle"),
    "german": ("de", "juergen"),
    "italian": ("it", "giovanni"),
    "spanish": ("es", "lola"),
    "portuguese": ("pt", "rafael"),
    "dutch": ("nl", "daan"),
}
MAX_TEXT = 8192
MAX_REQUESTS = 16


class Service:
    def __init__(self, engine: Engine, language: str, tail_ms: int = 120):
        self.engine = engine
        self.language = language
        self.tag = LANGUAGES[language][0]
        self.tail = bytes(engine.rate * tail_ms // 1000 * 2)
        self.active = 0
        meta = {
            "installed": True,
            "version": version("pocket-tts"),
            "attribution": Attribution(
                name="Kyutai", url="https://github.com/kyutai-labs/pocket-tts"
            ),
        }
        voices = [
            TtsVoice(name=name, description=name, languages=[self.tag], **meta)
            for name in engine.states
        ]
        self.info = Info(
            tts=[
                TtsProgram(
                    name="pocket-tts",
                    description="Pocket TTS",
                    voices=voices,
                    supports_synthesize_streaming=True,
                    **meta,
                )
            ]
        )

    def voice(self, request) -> str:
        if request.text_format not in (None, "text"):
            raise ValueError("Only plain text is supported")
        voice = request.voice
        if voice:
            if voice.speaker:
                raise ValueError("Select a voice name without a speaker")
            if (
                voice.language
                and voice.language.lower().replace("_", "-").split("-")[0] != self.tag
            ):
                raise ValueError("Language is not installed")
            if voice.name:
                if voice.name not in self.engine.states:
                    raise ValueError("Voice is not installed")
                return voice.name
        return next(iter(self.engine.states))


class LimitedReader:
    """Bound length-prefixed reads before Wyoming allocates a full event body."""

    def __init__(self, reader: asyncio.StreamReader):
        self.readline = reader.readline
        self.feed_eof = reader.feed_eof
        self._reader = reader

    async def readexactly(self, size: int) -> bytes:
        if size > 128 * 1024:
            raise ValueError("Wyoming event too large")
        return await self._reader.readexactly(size)


class Handler(AsyncEventHandler):
    def __init__(self, service: Service, reader, writer):
        super().__init__(LimitedReader(reader), writer)
        self.service = service
        self.response = None
        self.streaming = False
        self.idle = None
        self._reset_timeout()

    def _reset_timeout(self):
        if self.idle:
            self.idle.cancel()
        self.idle = asyncio.get_running_loop().call_later(90, self.writer.close)

    async def disconnect(self):
        self.idle.cancel()
        if self.response:
            self.response.cancel()
            await asyncio.gather(self.response, return_exceptions=True)

    async def write_event(self, event):
        async with asyncio.timeout(10):
            await super().write_event(event)
        self._reset_timeout()

    async def handle_event(self, event: Event) -> bool:
        self._reset_timeout()
        try:
            if Describe.is_type(event.type):
                await self.write_event(self.service.info.event())
                return True
            if self.streaming:
                if Synthesize.is_type(event.type):
                    # HA repeats the whole message for non-streaming servers.
                    return True
                if SynthesizeChunk.is_type(event.type):
                    self._feed(SynthesizeChunk.from_event(event).text)
                elif SynthesizeStop.is_type(event.type):
                    self._feed("", final=True)
                    self.streaming = False
                else:
                    raise ValueError("Expected text chunk or stream stop")
            elif SynthesizeStart.is_type(event.type) or Synthesize.is_type(event.type):
                if self.response and not self.response.done():
                    raise ValueError("Previous response still active")
                if self.service.active >= MAX_REQUESTS:
                    raise ValueError("Server busy")
                streaming = SynthesizeStart.is_type(event.type)
                request = (SynthesizeStart if streaming else Synthesize).from_event(event)
                voice = self.service.voice(request)
                self.buffer = Sentences()
                self.size = 0
                self.queue = asyncio.Queue()
                self.streaming = streaming
                if not streaming:
                    self._feed(request.text, final=True)
                self.service.active += 1
                self.response = asyncio.create_task(self._respond(voice, streaming))
                self.response.add_done_callback(self._finished)
            else:
                raise ValueError("Expected describe, synthesize or synthesize-start")
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            if self.response:
                self.response.cancel()
            message = str(exc) if isinstance(exc, ValueError) else "Invalid request"
            await self.write_event(Error(text=message, code="invalid-request").event())
            return False
        return True

    def _finished(self, task):
        self.service.active -= 1
        if not task.cancelled() and task.exception():
            self.writer.close()
            _LOG.debug("Response interrupted", exc_info=task.exception())

    def _feed(self, text, final=False):
        if not isinstance(text, str) or self.size + len(text) > MAX_TEXT:
            raise ValueError(f"Expected up to {MAX_TEXT} characters")
        self.size += len(text)
        # At least one input character per entry, bounded by MAX_TEXT.
        for sentence in self.buffer.feed(text, final=final):
            self.queue.put_nowait(sentence)
        if final:
            self.queue.put_nowait(None)

    async def _respond(self, voice, streaming):
        start = monotonic()
        engine = self.service.engine
        fmt = {"rate": engine.rate, "width": 2, "channels": 1}
        samples = 0

        async def send(data):
            nonlocal samples
            if not samples:
                await self.write_event(AudioStart(**fmt).event())
                _LOG.debug("First PCM after %.3fs", monotonic() - start)
            await self.write_event(AudioChunk(audio=data, **fmt).event())
            samples += len(data) // 2

        try:
            while (sentence := await self.queue.get()) is not None:
                await engine.speak(voice, normalize(sentence, self.service.language), send)
            if not samples:
                await self.write_event(AudioStart(**fmt).event())
            elif self.service.tail:
                await send(self.service.tail)
            await self.write_event(AudioStop().event())
            if streaming:
                await self.write_event(SynthesizeStopped().event())
            _LOG.info("Completed %.2fs audio in %.2fs", samples / engine.rate, monotonic() - start)
        except (ConnectionError, TimeoutError):
            self.writer.close()
        except Exception:  # noqa: BLE001 - translate model failures to Wyoming errors
            _LOG.exception("Synthesis failed")
            try:
                await self.write_event(
                    Error(text="Synthesis failed", code="synthesis-failed").event()
                )
            finally:
                self.writer.close()


async def health(host: str, port: int) -> bool:
    async with asyncio.timeout(5):
        async with AsyncTcpClient(host, port) as client:
            await client.write_event(Describe().event())
            event = await client.read_event()
            return bool(
                event
                and Info.is_type(event.type)
                and any(
                    t.name == "pocket-tts"
                    and t.installed
                    and t.voices
                    and t.supports_synthesize_streaming
                    for t in Info.from_event(event).tts
                )
            )
