# Upstream and attribution

This implementation uses the public Python API of [Kyutai Pocket TTS](https://github.com/kyutai-labs/pocket-tts)
([MIT](https://github.com/kyutai-labs/pocket-tts/blob/main/LICENSE))
and the [Wyoming library](https://github.com/OHF-Voice/wyoming)
([MIT, Michael Hansen](https://github.com/OHF-Voice/wyoming/blob/main/LICENSE.md)).
The Docker image installs packages with their distribution metadata.
It does not bundle weights, voice prompts or user credentials.

The default inference assets are [Kyutai's public Pocket TTS model](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning)
and the [casual voice of Alba MacKenna](https://huggingface.co/kyutai/tts-voices#alba-mackenna),
both published under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Regression WAVs are synthetic speech generated with these assets.
Check the [voice catalogue and individual terms](https://huggingface.co/kyutai/tts-voices)
before using other voices. No voice upload or cloning endpoint is provided.

## Interoperability references

Reviewed on 16 December 2026 for behavior. No source files vendored.

- [Home Assistant Core Wyoming TTS provider](https://github.com/home-assistant/core/blob/8192f92617ce7d51c40b49bf87d6f68c194ac0e0/homeassistant/components/wyoming/tts.py)
  (Apache 2.0) and its [dependency pin](https://github.com/home-assistant/core/blob/8192f92617ce7d51c40b49bf87d6f68c194ac0e0/homeassistant/components/wyoming/manifest.json).
- [Wyoming streaming TTS contract](https://github.com/OHF-Voice/wyoming/blob/a0494c8/README.md).
- [bejak1999's Pocket TTS wrapper](https://github.com/bejak1999/pocket-tts-wyoming/tree/8c28f75)
  (MIT, 2026 bejak1999). An independent implementation informed by the
  wrapper's handling of sentence boundaries, client replay and playback buffers.
- [Pocket TTS releases](https://pypi.org/project/pocket-tts/4.0.1/) and
  [upstream dependency lock](https://github.com/kyutai-labs/pocket-tts/blob/046e5cb/uv.lock).
