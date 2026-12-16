import argparse
import asyncio
import logging
import math
import re
from functools import partial

from wyoming.server import AsyncTcpServer

from .engine import Engine
from .server import LANGUAGES, Handler, Service, health

_LOG = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Pocket TTS over Wyoming")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=10200)
    parser.add_argument("--health", action="store_true", help="Check a running server and exit")
    parser.add_argument("--language", choices=LANGUAGES, default="english")
    parser.add_argument("--voices", help="Comma-separated built-in names, default first")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--steps", type=int, default=1)
    parser.add_argument("--eos-threshold", type=float)
    parser.add_argument("--frames-after-eos", type=int)
    parser.add_argument("--tail-ms", type=int, default=120)
    parser.add_argument(
        "--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"], default="INFO"
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=args.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    for name in ("pocket_tts", "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    if not 1 <= args.port <= 65535:
        parser.error("Invalid TCP port")
    if args.health:
        try:
            ok = asyncio.run(health(args.host, args.port))
        except OSError:
            ok = False
        raise SystemExit(0 if ok else 1)

    voices = [s.strip() for s in (args.voices or LANGUAGES[args.language][1]).split(",")]
    if not all(re.fullmatch("[a-z0-9_]+", name) for name in voices):
        parser.error("Use built-in voice names")
    if not (
        1 <= args.threads <= 64
        and 1 <= args.steps <= 32
        and 0 <= args.tail_ms <= 2000
        and (args.temperature is None or 0 <= args.temperature <= 2)
        and (args.eos_threshold is None or math.isfinite(args.eos_threshold))
        and (args.frames_after_eos is None or 1 <= args.frames_after_eos <= 50)
    ):
        parser.error("Invalid synthesis parameters")
    _LOG.info("Loading %s model and voices %s", args.language, voices)
    engine = Engine.load(
        args.language,
        voices,
        args.threads,
        args.frames_after_eos,
        temp=args.temperature,
        sampler_decode_steps=args.steps,
        eos_threshold=args.eos_threshold,
    )
    try:
        service = Service(engine, args.language, args.tail_ms)
        server = AsyncTcpServer(args.host, args.port)
        _LOG.info("Starting Wyoming on %s:%s", args.host, args.port)
        asyncio.run(server.run(partial(Handler, service)))
    except KeyboardInterrupt:
        pass
    finally:
        engine.close()


if __name__ == "__main__":
    main()
