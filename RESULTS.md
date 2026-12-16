# Test record, 16 December 2026

Linux x86-64, Intel Core i5-1334U, CPython 3.13.15, Pocket TTS 4.0.1,
torch 2.14.1+cpu, Wyoming 1.12.0, one intra-op thread, English and alba.
Timings are individual observations on a shared machine. Commands are in
[the README](README.md).

## Milestone checks

1. The initial dependency resolution passed metadata checks but failed model
   load because tokenizers 1.0 removed `get_vocab_size`. The upstream pins
   tokenizers 0.23.2 and huggingface-hub 1.32.0 fixed the environment.
   `uv pip check` passed for 49 installed distributions. Direct synthesis of
   “Welcome home.” yielded 14 tensors and 28,800 samples at 24 kHz.
2. Text tests passed for every two-part split and character-at-a-time input
   on the fixtures. The tests exposed a split after °C being treated as an
   initial and km/h being matched as km. Both are covered by regressions.
3. Engine tests passed for immediate delivery, saturation, one-sample tails,
   prompt reuse, blocked cancellation, serialization and recovery after errors.
4. Loopback tests passed for discovery, ordinary requests, streaming with
   replay, connection reuse, invalid events, limits and disconnects. The
   combined text, engine and service suite passed 15 tests.
5. The real-model loopback run below passed with the cache populated and
   `HF_HUB_OFFLINE=1`. Model and voice load took 2.183 s. Peak process RSS
   was 1,020 MiB through the two server tests, including the local client.
6. Tested Docker Engine 29.8.2 rootless and Compose 5.4.0 on an isolated
   daemon with loopback port 39181. Compose config, image build, initial
   download, health, rebuild with retained volume, non-root execution and
   both synthesis modes passed. Docker reported 717.4 MiB in use after
   requests. This is a point-in-time container reading, distinct from peak RSS.

## Real-model loopback

| Mode | First nonzero PCM | Final fragment sent | Total elapsed | Audio | Audio / elapsed | Real-time factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 0.147 s | whole message | 2.560 s | 9.440 s | 3.69× | 0.271 |
| Streaming | 1.145 s | 1.811 s | 3.506 s | 9.440 s | 2.69× | 0.371 |

The first sentence completed in fragment six, about one second into the
stream. The streaming figures include artificial input delays. Both modes
returned 226,560 samples. The streaming WAV exactly matched the direct
normalized WAV. In the ordinary WAV, 101 samples differed by one 16-bit
step. The direct normalized call took 2.349 s. Direct synthesis of the
original digits took 2.680 s for 10.56 s of audio.

The first run was byte-identical across all three normalized paths. A
repeat exposed 91 samples differing by one step from direct inference.
The comparison now reports exact differences and permits one step with
zero tolerance for length changes. No missing boundary samples were
observed for this fixture. This comparison cannot detect an error common
to the model outputs or certify pronunciation.

## Home Assistant client check

Ran the inspected provider's `async_get_tts_audio`, `_write_tts_message`
and `_read_tts_audio` methods in a separate temporary harness against both
the native server and the final container, using Wyoming 1.11.0. Supplied
the service address and option constants outside the Core runtime and
parenthesized exception tuples for Python 3.13. The container returned a
75,840-frame ordinary WAV. The streaming reader received a WAV header and
55 PCM chunks. First nonzero PCM arrived at 0.073 s and the final text was
sent at 1.003 s. The independent repository smoke test also passed.

No live Home Assistant installation, LLM, network satellite or physical
speaker was used. Native timing and container timing used different texts
and fragmentation schedules. No existing production service was changed.
