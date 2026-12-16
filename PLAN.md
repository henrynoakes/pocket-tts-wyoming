# Implementation milestones

Written before implementation, 16 December 2026. Each milestone has a test gate.
Use loopback and ephemeral ports for tests. Leave existing services alone.

1. **Upstream contract and dependencies.** Inspect Pocket TTS, Wyoming,
   Home Assistant and the reference wrapper. Lock a CPU environment. Check
   the installed public API, load a bundled voice and run direct inference.
2. **Text preparation.** Build a conservative incremental sentence buffer
   and English context rules. Test every split of representative numbers,
   dates, times, units, abbreviations and years, including the final tail.
3. **Audio engine.** Preload one model and configured voices. Serialize
   generation off the event loop, preserve all samples and cooperate with
   cancellation. Test first-frame delivery, cleanup, errors and contention.
4. **Wyoming service.** Implement discovery, health, configuration, ordinary
   and duplex synthesis. Use official TCP clients with delayed input, the
   compatibility replay, disconnects, errors and simultaneous requests.
5. **Real-model regression.** Run both modes on loopback. Record first PCM
   vs last text, real-time factor and peak RSS. Save year fixtures and
   compare the same prompts via direct Pocket TTS and the service.
6. **Deployment and documentation.** Build a non-root CPU image and Compose
   project. Validate configuration and exercise deployment with an isolated
   Docker daemon if available. Rerun tests and record evidence and limits.

## Inspection notes

- Pocket TTS 4.0.1 (upstream 046e5cb) exposes load_model,
  get_state_for_audio_prompt and generate_audio_stream. Generation accepts
  complete strings, copies voice state by default, accepts a stop event
  and is not thread-safe.
- Wyoming 1.12.0 (a0494c8) describes the streaming sequence in its README.
  Home Assistant core dev (8192f926, Wyoming 1.11.0) writes chunks and
  reads audio concurrently. It repeats the entire input in synthesize before
  synthesize-stop. Streaming reads end on synthesize-stopped. Ordinary
  synthesis ends on audio-stop. Announce supports_synthesize_streaming.
- Reviewed bejak1999/pocket-tts-wyoming (8c28f75), including sentence
  detection, stream replay handling, worker queue and response padding.
  Implement independently, without the web or voice management service.
