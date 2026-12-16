# Pocket TTS for Wyoming

A CPU speech server for Home Assistant Assist. One process preloads one
Pocket TTS language model and a set of built-in voices. It accepts ordinary
text and incremental Wyoming input, then streams mono 16-bit PCM at the
model rate (24 kHz in the English tests). No web service is started.

## Run with Docker Compose

```sh
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
docker compose logs --tail 30 pocket-tts
docker compose exec -T pocket-tts python -m pocket_tts_wyoming --health
```

The default endpoint is **127.0.0.1 port 10200**. The first start downloads
public weights, tokenizer and voice embeddings from Hugging Face into the
`model-cache` volume (about 216 MiB for English with alba here). Allow time
for the download. A credential is unnecessary for the tested model. The
image runs as UID 10001 with a read-only root filesystem under Compose.
`docker compose down` preserves the cache.

For Home Assistant on another machine, create a project `.env` with the
server's actual LAN address, then rerun the Compose command. For example,

```dotenv
BIND_IP=192.168.1.20
WYOMING_PORT=10200
TTS_LANGUAGE=english
TTS_VOICES=alba,anna
TTS_THREADS=1
LOG_LEVEL=INFO
```

Wyoming uses unauthenticated TCP. Restrict access to trusted clients. In
Home Assistant add the [Wyoming Protocol integration](https://www.home-assistant.io/integrations/wyoming/)
using the reachable host and published port. Select Pocket TTS as the
speech output in the Assist pipeline. A Home Assistant container on a
different network cannot use the host's loopback address. Early speech
requires an upstream conversation agent and pipeline that supply text
incrementally. Player buffering also affects when speech becomes audible.

## Run from source

Use Linux, CPython 3.13 and uv (tested with 0.13.16). The lock targets
x86-64 and aarch64 Linux. Only x86-64 was exercised. The CPU PyTorch index
is scoped to torch. Run from the repository root.

```sh
uv sync --locked
uv pip check
uv run --locked python -m pocket_tts_wyoming --voices alba,anna --threads 1
# In another terminal
uv run --locked python -m pocket_tts_wyoming --health
```

The health command exits 0 when a Wyoming Describe request returns an
installed streaming Pocket TTS program with voices. It does not load
weights or perform synthesis. To use a populated cache without network
access, set `HF_HUB_OFFLINE=1` in the server environment. For Compose,
add it under the service's `environment` after populating the volume.

## Configuration

Use `python -m pocket_tts_wyoming --help` for CLI options. Compose maps
the variables above to CLI arguments. For advanced options append argument
and value pairs to the service's `command` list. Retain the internal bind
address 0.0.0.0 and port 10200 in Compose so the port mapping and health
check continue to work.

| Option | Default | Meaning |
| --- | --- | --- |
| `--host`, `--port` | 127.0.0.1, 10200 | TCP listener or health target |
| `--language` | english | One model per process |
| `--voices` | Language default | Comma-separated built-in names, first is default |
| `--threads` | 1 | PyTorch intra-op threads, 1–64. Pocket also uses decoder and generation threads |
| `--temperature` | Model setting | Sampling temperature, 0–2 |
| `--steps` | 1 | Sampler decode steps, 1–32. More steps cost CPU time |
| `--eos-threshold` | Model setting | Finite end-of-speech threshold |
| `--frames-after-eos` | Model setting | Extra frames after end of speech, 1–50. Low settings can clip words |
| `--tail-ms` | 120 | Silence once after the last frame, 0–2000 ms |
| `--log-level` | INFO | DEBUG, INFO, WARNING or ERROR |

Language defaults are english/alba, french/estelle, german/juergen,
italian/giovanni, spanish/lola, portuguese/rafael and dutch/daan. Check
[upstream voice availability and terms](UPSTREAM.md). A missing voice
fails startup. Only preloaded names are accepted from the network. Use
separate instances and ports for multiple simultaneous languages. The
service accepts plain text. SSML, speaker IDs and voice uploads are unsupported.

## Streaming and limits

- `synthesize` alone produces one `audio-start`, PCM chunks and `audio-stop`.
- After `synthesize-start`, input and output run concurrently. Each
  `synthesize-chunk` is appended verbatim. Sentence boundaries release
  text to Pocket TTS. Long clauses can be released after 100 characters
  and long unpunctuated passages can break between words after 160.
  A trailing decimal point after a digit waits for lookahead. Short or
  ambiguous fragments may wait for the next chunk or end of input.
- The full `synthesize` replay sent by Home Assistant during streaming
  is ignored. `synthesize-stop` flushes the pending tail. One audio
  envelope spans all sentences. `synthesize-stopped` follows the final
  `audio-stop`. The server never strips quiet frames, trims overlaps or
  drops a partial PCM block. Prosody can change across model calls.
- The model API takes complete text spans and supplies incremental audio.
  One inference worker serializes access by span and copies preloaded voice
  state. A slow writer applies backpressure. Disconnect to cancel. The
  server signals Pocket's stop event and drains the iterator on the worker
  before reuse. A long running span can delay other clients.
- One active response per connection, up to 16 outstanding requests,
  8,192 text characters per request, 128 KiB per length-prefixed read,
  90 seconds of inactivity and 10 seconds per write. Invalid requests
  return Wyoming errors. Malformed or oversized frames may close the socket.

### Text rules

English rules expand signed integers, grouped thousands, decimals, leading
zeroes, years, valid ISO dates and day/month/year slash dates, HH:MM times,
common measurements, titles and abbreviations. For example, `in 1944`
becomes “in nineteen forty four”, while `1944 W` becomes “one thousand nine
hundred and forty four watts”. A bare 1000–2199 near punctuation is generally
a year. A unit takes priority. See [the rule tables](pocket_tts_wyoming/text.py)
and [split tests](tests/test_text.py).

These are deterministic heuristics. Ambiguous counts, identifiers, URLs,
ranges, unfamiliar abbreviations and other date conventions can sound wrong.
Other languages use the same segmentation and pass the words to Pocket TTS
without English expansions. Only English with alba was tested with real
weights. No guarantee of pronunciation or gapless playback is implied.

## Verification

```sh
# Unit and TCP tests use a controlled model and no model downloads
uv run --locked python -m unittest -v
# Real model, local ephemeral TCP listener, writes artifacts/
uv run --locked python -m tests.regression
# Exercise a running development or test deployment
uv run --locked python -m tests.smoke --host 127.0.0.1 --port 10200
```

The smoke test withholds the second sentence until nonzero PCM arrives.
The regression sends ten fragments spaced 200 ms apart, splitting years,
an ISO date and a decimal. It measures from request start to the first
nonzero PCM and asserts that it precedes the final fragment. It generates
`standard.wav`, `streaming.wav`, `direct-raw.wav`, `direct-normalized.wav`
and `results.json` in the ignored `artifacts/` directory. The corpus includes
1095, 1099, 1187, 1944 and 1940.

Compare direct raw digits with direct normalized speech to evaluate the text
rules. Compare direct normalized speech with the two Wyoming recordings to
isolate transport and boundary errors. The latter comparison resets the
PyTorch seed to 431, uses the same sentence prompts and disables tail padding.
It requires equal sample counts and at most one 16-bit step per sample.
The JSON also records exact equality. Hardware and scheduling can affect
reproducibility. Listening is still needed to judge pronunciation.

See [measured results](RESULTS.md), [implementation plan](PLAN.md) and
[upstream references and licences](UPSTREAM.md).
