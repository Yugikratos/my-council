# My Council

[![CI](https://github.com/Yugikratos/my-council/actions/workflows/ci.yml/badge.svg)](https://github.com/Yugikratos/my-council/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)

**My Council** is a local-first desktop AI companion: six Greek-myth personas
(Heracles, Hermes, Athena, Prometheus, Apollo and Hestia, collectively *the
Council*) live in a small always-on-top Electron widget, share one persistent
memory, know about each other, and talk back out loud. Everything runs offline
on a laptop with a 4GB GPU: Gemma 4 E2B through Ollama for replies, ChromaDB with
ONNX MiniLM embeddings for memory and routing, Piper for speech out and
faster-whisper for speech in. No cloud, no token cost. An optional `/deep`
prefix sends a single turn to the Gemini free tier.

![The six Council members: Heracles, Hermes, Athena, Prometheus, Apollo and Hestia](docs/council.png)

![Recording of the widget: all six members answer "Council, should I take the risky job or the safe one?"](docs/council-demo.webp)

*A real recording of the desktop widget at normal speed, with Gemma 4 E2B already
loaded. Each reply is also spoken aloud, and the avatar and theme follow the
voice; the recording has no sound.*

```mermaid
flowchart LR
    UI["UI / Electron widget<br/>(public/*, main.js)"] -->|"POST /api/chat (SSE)"| EX["Express server<br/>(server/)"]
    EX --> RT["ONNX semantic router<br/>(lexical → MiniLM → sticky)"]
    RT --> PP["Persona prompts<br/>(server/personas)"]
    PP --> OL["Ollama · gemma4:e2b<br/>(4k context, GPU + CPU)"]
    EX <-->|"store / retrieve"| MEM[("Memory service<br/>FastAPI + ChromaDB<br/>partitioned by persona")]
    MEM -.->|"idle consolidation"| OL
    OL -->|"tokens"| SS["Sentence streamer"]
    SS --> TTS["Piper TTS<br/>(FIFO, CPU)"]
    TTS -->|"audio events"| UI
    UI -->|"mic audio"| STT["faster-whisper STT<br/>(CPU int8)"]
    STT -->|"transcript"| EX
```

### Engineering decisions

- **4GB VRAM guard.** Gemma 4 E2B with a 4k context only partly fits the GTX
  1650, so nothing else touches the GPU: embeddings, routing, TTS and STT all run
  on CPU. Long-term recall comes from retrieval, not a big context window.
- **Zero-VRAM routing.** Picking which Council member answers costs no second
  model: a regex pass for names and vocatives, then cosine similarity against
  persona anchors using the MiniLM model already loaded for memory (under 15ms on
  CPU), then "sticky speaker" for short follow-ups.
- **Six separate voices, one question.** "Council, ..." makes all six members
  answer. Each is prompted separately and never sees the others' replies, because
  a small model copies any voice it is shown.
- **Memory partitioning and consolidation.** Every memory carries
  `visibility`/`target` metadata and retrieval filters at the index, so a private
  chat with one persona never leaks into another's context. While the user is
  idle, a background job distils raw turns into facts, archives the originals and
  stops the moment a new message arrives so the GPU is free.
- **Sentence-streamed TTS.** Replies are cut into sentences as tokens arrive and
  fed to a single-worker Piper queue, so the first sentence is spoken while the
  model is still writing the rest.

Personas were redesigned in v3 as an original Greek mythology council; memory-service/migrate_v3_greek.py migrates older stores.

See [`CLAUDE.md`](./CLAUDE.md) for the full vision, personas, and architecture.

## Status — MVP complete + voice

The full local loop works: chat, shared cross-session memory, persona switching,
a desktop avatar widget, **and voice both ways** — local Piper TTS speaks each
reply and local faster-whisper STT lets you talk back. Close everything, reopen
tomorrow, and any persona can recall relevant things from past conversations with
**any** persona. All seven MVP steps are done; remaining work (wake word, richer
lip-sync, mood tracking) is Phase 2.

What works now:

- Node.js + Express backend, streaming replies from local Ollama (`gemma4:e2b-it-qat`)
- Plain HTML/CSS/JS chat UI — no React, no build step (runs in a browser at
  `localhost:3000`, or in the Electron desktop widget below)
- **Desktop avatar widget (Electron):** a frameless, transparent, always-on-top
  window shows the active persona's portrait in a corner of the desktop. Drag the
  avatar to move it; click 💬 to collapse/expand the chat panel. The portrait
  fade-swaps when you switch personas and pulses while a reply is generating.
  Launch with `npm run start:widget` (see [below](#run-as-a-desktop-widget-electron)).
- **Animated avatar states:** beyond the static portrait, each persona has
  per-state GIFs — a *thinking* loop while the reply generates and a *talking*
  loop while TTS audio plays — with a fallback to the static PNG when an asset is
  missing, so it never breaks on a persona that only has a base image.
- **Local voice — both ways (optional, fail-soft):**
  - **TTS (out):** each reply is spoken aloud by local **Piper**, with a
    per-persona voice (deep/slow for Heracles, quick for Hermes) and optional ffmpeg
    pitch-shift. (See [Local TTS — Piper](#local-tts--piper-optional).)
  - **STT (in):** tap the 🎤 to talk instead of type. A local **faster-whisper**
    service transcribes your speech; a silence detector auto-stops and submits,
    then listening resumes after the persona replies. (See
    [Voice input — faster-whisper](#voice-input--faster-whisper-optional).)
  - Both are fully optional and degrade gracefully: with no Piper binary, no voice
    models, or the STT service down, the app just runs text-only and never errors.
- All six personas of the Greek Council — Heracles, Hermes, Athena, Prometheus,
  Apollo, Hestia — each in character and aware it is one of the Council
- **Ask the whole Council:** start a message with `Council,` (e.g. *"Council, should
  I take the risky job?"*) and all six members answer in turn, one short verdict
  each, spoken in their own voices. Anything else gets one member, as usual.
- Header persona picker; switching keeps one continuous, correctly-attributed
  transcript (only the active persona ever occupies the assistant role)
- **Shared long-term memory** across sessions via local ChromaDB: each exchange
  is stored verbatim, tagged with the active persona + timestamp; each new turn
  semantically retrieves only the most relevant past entries and injects them as
  attributed reference context (so a persona can recall and reference what you
  told another persona, without imitating that persona's voice)
- **Optional `/deep` cloud turn:** prefix a message with `/deep` to route just
  that turn to Google Gemini (free tier) instead of local Gemma — same persona,
  memory, and voice rules. Falls back to local automatically if unavailable; the
  reply is badged "Deep Mind" only when it genuinely came from the cloud. (See
  [Hybrid cloud — `/deep`](#hybrid-cloud--deep-optional).)
- **Graceful degradation:** if the memory service is down, chat still works in
  the current session and the UI says memory is unavailable — it never crashes

## v2 Enterprise Architecture

My Council v2 upgrades the system to an enterprise-grade multi-agent runtime, addressing vector data isolation, GPU VRAM constraints, sentence-level latency, and long-term memory compaction.

```
========================================================================================
                                 MY COUNCIL v2 ARCHITECTURE
========================================================================================

    [ User Audio / Text ]
              │
              ├──► (STT Service: faster-whisper CPU) ──► Transcript
              ▼
   ┌───────────────────────────────────────────────────────────────────────────────┐
   │                    THREE-TIER ORCHESTRATOR ROUTER                             │
   │                                                                               │
   │  [User Input]                                                                 │
   │        │                                                                      │
   │        ▼                                                                      │
   │  [Tier 1: Lexical Parser (<1ms)] ──(Match: @athena, "Hey Hermes")──► [Route]  │
   │        │ (No match)                                                           │
   │        ▼                                                                      │
   │  [Tier 2: ONNX Semantic Router (<15ms, CPU)] ──► Cosine vs Persona Anchors   │
   │        │ (Low confidence < 0.35 OR < 4 words)                                 │
   │        ▼                                                                      │
   │  [Tier 3: Sticky Speaker Guard] ───────────────► Retain Current Persona       │
   └──────────────────────────────────────┬────────────────────────────────────────┘
                                          │ Active Persona Selected
                                          ▼
   ┌───────────────────────────────────────────────────────────────────────────────┐
   │                   CHROMADB PARTITIONED MEMORY (RBAC)                          │
   │                                                                               │
   │  Query Vector ──► [Hard Boolean Filter] ──► Filter:                           │
   │                   {"$or": [{"visibility": "public"},                          │
   │                            {"target": active_persona},                        │
   │                            {"target": "all"}]}                                │
   │                   (Private memories of other personas excluded at index level)│
   └──────────────────────────────────────┬────────────────────────────────────────┘
                                          │ Grounded Context
                                          ▼
   ┌───────────────────────────────────────────────────────────────────────────────┐
   │                     ISOLATED PROMPT & LLM GENERATION                          │
   │                                                                               │
   │  [Active Persona System Prompt] + [Attributed Memories] + [History]           │
   │  ──► Local Gemma 4 E2B (Ollama, GPU+CPU) / Optional Gemini Cloud (/deep)      │
   └──────────────────────────────────────┬────────────────────────────────────────┘
                                          │ Streamed Tokens
                                          ▼
   ┌───────────────────────────────────────────────────────────────────────────────┐
   │                    OVERLAPPED PIPELINE STREAMING (TTS)                        │
   │                                                                               │
   │  Token Stream ──► [Sanitizer & Reply Filter]                                  │
   │                         │                                                     │
   │                         ├──► [SSE Text Events] ──────────────► [Browser UI]   │
   │                         │                                                     │
   │                         └──► [Sentence Streamer (>=20 chars, regex)]          │
   │                                    │ Completed Sentence                       │
   │                                    ▼                                          │
   │                              [FIFO TTS Queue (Concurrency = 1)]               │
   │                                    │ Piper Synthesize (CPU)                   │
   │                                    ▼                                          │
   │                              [SSE Audio Events] ─────────────► [Voice Queue]  │
   │                              (Audio plays while next sentence generates!)     │
   └───────────────────────────────────────────────────────────────────────────────┘
                                          │
                   System Idle >= 5 min   │ (Preempted immediately on new chat turn)
                                          ▼
   ┌───────────────────────────────────────────────────────────────────────────────┐
   │                   SLEEP CYCLE CONSOLIDATION (ETL DAEMON)                      │
   │                                                                               │
   │  [Raw Turns (<=10)] ──► [Ollama Fact Distiller] ──► [Deduplication (<0.15)]  │
   │                                │                              │               │
   │                                ▼                              ▼               │
   │                     [raw_turns_archive.jsonl]       [consolidated_fact]       │
   │                     (Zero History Loss)             (Re-embedded in Chroma)   │
   └───────────────────────────────────────────────────────────────────────────────┘
```

### Architectural Highlights

1. **ChromaDB Memory Partitioning ("RBAC"):**
   - Primitive metadata attributes (`source`, `target`, `visibility`, `memory_type`, `schema_version: 2`) partition the vector space without crashing ChromaDB's primitive-only constraint.
   - Vector retrieval enforces boolean `$or` filtering at query time:
     `{"$or": [{"visibility": "public"}, {"target": active_persona}, {"target": "all"}]}`
   - 1-on-1 turns default to `visibility: "private"` and `target: "<active_persona>"`. Private memories between the user and Athena can never be retrieved by or leak into Heracles's context.

2. **Three-Tier Zero-VRAM Semantic Router:**
   - **Tier 1:** Instant regex detection (<1ms) for direct mentions (`@heracles`, `"Hey Hermes,"`, `"Athena: ..."`, alias `"Hercules"`).
   - **Tier 2:** In-memory semantic router running in the FastAPI memory service. Reuses the already-loaded `all-MiniLM-L6-v2` ONNX embedding model to compute cosine similarity against pre-computed persona anchor matrices in <15ms on CPU with 0MB extra GPU VRAM.
   - **Tier 3:** Conversational inertia guard: short follow-ups (< 4 words, e.g. *"Why?"*, *"Tell me more"*) or low-confidence matches (< 0.35) stick to the active speaker, preventing conversational whiplash.
   - **UI Toggle:** Includes a `⚡ Council` auto-route mode alongside manual persona locks, firing real-time SSE `{ type: "route" }` events to dynamically swap avatar and themes.

3. **Overlapped Pipeline Streaming (Sentence-Chunking):**
   - `SentenceStreamer` tokenizes the LLM stream in real time, respecting lookbehind guards for abbreviations (`Mr.`, `Dr.`, `vs.`, `e.g.`), decimals (`3.14`), and ellipsis (`...`), while enforcing a `>= 20 char` threshold to merge short interjections for natural prosody.
   - A single-worker FIFO TTS queue (`server/tts-pipeline.js`) isolates Piper execution, ensuring synthesis runs alongside token generation without saturating the CPU.
   - Segment 0 is spoken aloud in the client while subsequent sentences are still generating, reducing Time-To-First-Audio (TTFA) by ~60%.

4. **Background Memory Consolidation (Sleep Cycle ETL):**
   - When the system is idle for $\ge 5$ minutes, an asynchronous daemon triggers bounded micro-batch distillation ($\le 10$ raw turns).
   - Local Gemma 4 E2B distills enduring facts, promoting general facts to `visibility: "public"` while keeping private confessions `visibility: "private"`.
   - Semantic deduplication prevents near-duplicate insertions (cosine distance $< 0.15$).
   - Raw turns are appended to an append-only `raw_turns_archive.jsonl` backup before being pruned from active vector storage.
   - **Live Chat Preemption:** Any incoming user message immediately aborts Ollama's background generation, returning GPU priority to live chat.

## Project structure

```
my-council/
├── start-all.ps1          # launch all three services (memory + STT + app) in one go
├── start.bat              # one-click: memory + STT services, then the Electron widget
├── main.js                # Electron entry: frameless desktop widget (npm run start:widget)
├── server/
│   ├── index.js           # Express server: serves UI + POST /api/chat, /api/transcribe
│   ├── config.js          # Node-side config (Ollama, port, memory, cloud, tts, stt)
│   ├── env.js             # loads gitignored .env (zero-dependency)
│   ├── router.js          # 3-tier router: Tier 1 lexical mention parser + Tier 2/3 proxy
│   ├── router.test.js     # router unit tests
│   ├── sentence-streamer.js # real-time sentence tokenizer with abbreviation/ellipsis guards
│   ├── sentence-streamer.test.js # sentence streamer unit tests
│   ├── tts-pipeline.js    # asynchronous FIFO TTS synthesis queue (concurrency = 1)
│   ├── tts-pipeline.test.js # TTS pipeline concurrency & ordering unit tests
│   ├── idle-detector.js   # idle detector & instant live chat preemption daemon
│   ├── ollama.js          # Ollama client: streams /api/chat responses
│   ├── cloud.js           # Gemini client for /deep turns (key from env only)
│   ├── council.js         # "Council, ..." questions: one verdict from every member
│   ├── context.js         # builds prompt (attribution + RBAC-filtered memory injection)
│   ├── memory.js          # Node client for memory service (RBAC query + store)
│   ├── tts.js             # Piper synthesis + per-persona voices + ffmpeg pitch
│   ├── stt.js             # Node proxy to STT service
│   └── personas/          # one character sheet per persona + registry
├── memory-service/        # Python: local ChromaDB memory + semantic router + sleep cycle ETL
│   ├── app.py             # FastAPI: /store, /retrieve, /route, /consolidate
│   ├── config.py          # Python config (N, data path, port, model)
│   ├── router.py          # In-memory Zero-LLM semantic router using pre-computed anchors
│   ├── consolidator.py    # Sleep Cycle ETL: fact distillation, deduplication, archival
│   ├── migrate_v2.py      # Schema v2 RBAC migration script
│   ├── test_v2_features.py# Unit/integration tests for router and consolidator
│   ├── requirements.txt   # pinned deps (ChromaDB, numpy, onnxruntime, fastapi, uvicorn)
│   └── chroma-data/       # persisted memory (created at runtime; gitignored)
├── stt-service/           # Python: local faster-whisper wrapper (voice input)
│   ├── app.py             # FastAPI: /transcribe, /health (model loads once, CPU/int8)
│   ├── config.py          # Python config (model size, device, port 8001)
│   └── requirements.txt   # pinned deps (faster-whisper)
├── tools/piper/           # vendored Piper TTS (binary + voices; gitignored, .gitkeep only)
└── public/                # chat UI + desktop avatar
    ├── index.html
    ├── styles.css
    ├── app.js             # chat logic, SSE streaming, Council auto-route, /deep handling
    ├── avatar.js          # AvatarManager: portrait/GIF state swap (idle/thinking/talking)
    ├── voice.js           # VoiceManager: TTS playback queue + talking-state sync
    ├── mic.js             # MicManager: voice activation (toggle + silence detection)
    └── avatars/           # per-persona portrait PNG + thinking/talking GIFs
```

## Prerequisites

- **Node.js 18+** (the backend uses the built-in `fetch`)
- **Ollama** running, with the model pulled:
  ```powershell
  ollama pull gemma4:e2b-it-qat
  ```
- **Python 3.12** for the memory service (and the optional STT service). The
  memory engine (ChromaDB) needs native packages that don't yet have prebuilt
  Windows wheels on very new Pythons (e.g. 3.14), so use 3.12 specifically.
  Install it once:
  ```powershell
  winget install -e --id Python.Python.3.12
  ```
  (Open a fresh terminal afterward so `py -3.12` is found.)
- **Optional, for voice:** [Piper](#local-tts--piper-optional) for spoken replies
  (TTS) and the [STT service](#voice-input--faster-whisper-optional) for voice
  input. Both are opt-in — the app runs text-only without them. Their setup is in
  those sections below.

## One-time setup

```powershell
# From the repo root.

# 1. Node dependencies
npm install

# 2. Python 3.12 virtual environment for the memory service
py -3.12 -m venv .venv

# 3. Install the memory service's pinned dependencies into that venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r memory-service\requirements.txt

# 4. (Optional — voice input) a SEPARATE venv for the STT service, so
#    faster-whisper's deps stay clear of the memory service's pinned set.
#    start-all.ps1 / start.bat fall back to .venv if this isn't present.
py -3.12 -m venv .venv-stt
.\.venv-stt\Scripts\python.exe -m pip install --upgrade pip
.\.venv-stt\Scripts\python.exe -m pip install -r stt-service\requirements.txt
```

> If `.\.venv\Scripts\Activate.ps1` is ever blocked by execution policy, you do
> **not** need to activate — the commands above call the venv's `python.exe`
> directly. (To activate anyway: `Set-ExecutionPolicy -Scope Process RemoteSigned`.)

## Run it (Windows / PowerShell)

Make sure Ollama is running, then from the repo root:

```powershell
.\start-all.ps1
```

This opens three windows — the **memory service** (port 8000), the **STT service**
(port 8001), and the **My Council app** (port 3000). On first run the memory
service downloads its embedding model (~80 MB) and the STT service downloads the
faster-whisper model (~145 MB), each one time, so give them a few seconds. Then
open:

```
http://localhost:3000
```

> **One-click desktop launch:** `start.bat` does the same but launches the
> **Electron widget** instead of a browser app — it starts the memory + STT
> services minimized, then opens the always-on-top companion window.

### Running the services manually (instead of start-all)

```powershell
# Terminal 1 — memory service
.\.venv\Scripts\python.exe memory-service\app.py

# Terminal 2 — STT service (optional; for voice input)
.\.venv-stt\Scripts\python.exe stt-service\app.py

# Terminal 3 — app
npm start
```

### Run as a desktop widget (Electron)

To run My Council as a frameless desktop companion instead of a browser tab:

```powershell
# 1. Start the memory service so personas remember across sessions:
.\.venv\Scripts\python.exe memory-service\app.py

# 2. In another terminal, launch the widget:
npm run start:widget
```

The widget (`main.js`) starts the Express app **in-process** if port 3000 is free,
or hooks onto an already-running one — so it coexists with `start-all.ps1`. It
opens a transparent, always-on-top window: drag the avatar to reposition it, and
click 💬 to collapse or expand the chat. Electron is a dev dependency, so run
`npm install` once first to fetch it.

### Useful variants

```powershell
npm run dev                 # auto-restart the app on file changes
$env:MEMORY_ENABLED="false"; npm start   # run the app with memory off
```

## Hybrid cloud — `/deep` (optional)

Local Gemma handles every message by default. For a moment that needs more depth,
prefix your message with **`/deep`** and that one turn is routed to Google
**Gemini** (free tier) instead — same persona, same memory, same voice rules;
only the model behind the reply is stronger. Everything else stays local.

It is fully optional and **degrades gracefully**: if no key is set (or the cloud
call fails for any reason — rate limit, network, auth), the turn falls back to
local Gemma and the chat shows a short notice. Normal local chat never depends on
it and never crashes if it's missing.

### Set your Gemini API key (PowerShell)

Get a free key at <https://aistudio.google.com/apikey>, then pick one option.

**Option A — a local `.env` file (recommended; gitignored):**

```powershell
Copy-Item .env.example .env
# then edit .env and set:  GEMINI_API_KEY=your-key-here
```

**Option B — an environment variable:**

```powershell
# this PowerShell session only:
$env:GEMINI_API_KEY = "your-key-here"

# OR persist it for your user (reopen the terminal afterwards):
setx GEMINI_API_KEY "your-key-here"
```

> **Security.** The key is read only from the environment / `.env` (never
> hardcoded), is sent only to Google's official HTTPS endpoint via a request
> header, and is never logged, shown in the UI, or included in any error. `.env`
> and `.env.*` are gitignored; only `.env.example` (a placeholder) is committed.
> This repo is public — keep secrets out of it.

### Use it

Send a normal message for local Gemma, or start a message with `/deep`:

```
/deep What does it really mean to forgive someone who never apologised?
```

The `/deep` marker is stripped before the persona sees it, so a `/deep` message
to Heracles is still answered by **Heracles**, with the same memory and grounding.
The reply is stored to memory exactly like a local one. If cloud mode is
unavailable you'll get the local answer plus a one-line notice.

## Local TTS — Piper (optional)

Each persona's reply can be spoken aloud locally with **Piper**, a fast offline
neural TTS. Like everything else here it stays on your machine — no cloud, no
cost — and it is **fully optional**. With no `piper.exe` and no voice models
present, the app simply runs text-only: synthesis fails soft, the chat is
unaffected, and nothing errors. The whole feature is gated behind `TTS_ENABLED`
(default on), so you can also turn it off explicitly.

### Setup

Piper is **not** committed to this repo — the binary and voice models are large
and machine-specific, so each clone vendors its own (this is a public repo).
Download the Windows `piper.exe` from the Piper releases page
(<https://github.com/rhasspy/piper/releases>) and place it in `tools/piper/`.
Then grab one or more voice models — each is a pair, a `.onnx` file **and** its
matching `.onnx.json` — and drop both into `tools/piper/voices/`. These paths
are gitignored by design; only the folder structure (via a `.gitkeep`) is
tracked, so a fresh clone has the layout ready but no binaries.

The default Council uses six voices from
[rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices):
`en_GB-alan-medium` (Heracles), `en_US-joe-medium` (Hermes),
`en_GB-jenny_dioco-medium` (Athena), `en_US-norman-medium` (Prometheus),
`en_US-bryce-medium` (Apollo) and `en_US-amy-medium` (Hestia). A missing voice
only silences that member; the others still speak.

The per-persona voice map lives in [`server/config.js`](./server/config.js)
under `tts.voices`. The filenames there are sensible defaults — swap them for
whatever voices you download. Each persona can also tune `length_scale` (speech
speed/weight; above `1.0` is slower and heavier), the `noise_scale` / `noise_w`
knobs (expressiveness), and `pitch` (below `1.0` is deeper), so the voice fits
the character: deep and slow for Heracles, quick and bright for Hermes.

The `pitch` knob needs **ffmpeg**, a second optional dependency. Piper itself has
no pitch control, so the shift is applied as a quick post-processing pass on the
synthesized WAV. ffmpeg is resolved from your `PATH` by default (override with
`FFMPEG_PATH`, mirroring `piperPath`). It too fails soft: with ffmpeg present,
each persona's `pitch` is applied (this is what gives Heracles his low register);
without it, synthesis still works and serves the un-shifted Piper output — chat
is never affected, you just lose the deepening effect. A persona with `pitch` of
`1.0` (the default) skips ffmpeg entirely.

Synthesis runs CPU-side, so it doesn't compete with Gemma for the GTX 1650's
4 GB of VRAM — the GPU stays free for the language model.

## Voice input — faster-whisper (optional)

The mirror of TTS: instead of typing, tap the **🎤** and talk. A small local
**faster-whisper** service (`stt-service/`, port 8001) transcribes your speech
and drops the text into the composer, which submits like any other turn. It runs
CPU-only at `int8` so — like Piper — it never competes with Gemma for the GPU.

It's **fully optional and fails soft** end-to-end: deny mic permission, record
silence, or leave the STT service off and you just get a brief notice — chat is a
separate path and is never affected. The proxy route (`/api/transcribe`) is gated
behind `STT_ENABLED` (default on); the browser never talks to the Python service
directly.

### How it works (UX)

Tap 🎤 to start listening. A built-in **silence detector** auto-stops a few
seconds after you finish speaking, transcribes, and submits the turn — then
listening **resumes automatically** once the persona finishes its spoken reply,
so you can hold a hands-free back-and-forth. Tap 🎤 again to stop, or just submit
a typed message and it stands down. Tuning (silence window, speech threshold)
lives at the top of [`public/mic.js`](./public/mic.js).

### Setup

The STT service uses its own Python 3.12 venv (`.venv-stt`) — see step 4 of
[One-time setup](#one-time-setup). `start-all.ps1` / `start.bat` launch it
automatically (falling back to the shared `.venv` if `.venv-stt` is absent). On
first run faster-whisper downloads its model (~145 MB for the default `base`)
into the Hugging Face cache. Model size, device, and decoding params are
configurable in [`stt-service/config.py`](./stt-service/config.py) (e.g.
`COUNCIL_STT_MODEL=small` for more accuracy at higher latency).

## Persistence test (prove memory survives a restart and is shared)

1. Start the services (`.\start-all.ps1`) and open http://localhost:3000.
2. With **Heracles** active, tell him something specific, e.g.
   *"My dog's name is Mochi and she just turned three."*
3. **Fully stop the services** (close the windows, or Ctrl+C in each).
4. Start them again (`.\start-all.ps1`), reload the page.
5. Switch to **Hestia** and ask: *"Do you remember my dog?"*
6. Hestia should recall **Mochi** and attribute it correctly — that you mentioned
   it to **Heracles** earlier — proving memory persisted across a full restart and
   is shared across personas.

You can also check the store directly:

```powershell
# entry count
Invoke-WebRequest http://127.0.0.1:8000/health -UseBasicParsing | Select-Object -Expand Content
```

## Configuration

**Node side** — [`server/config.js`](./server/config.js) (env-overridable):

| Setting        | Env var          | Default                       |
| -------------- | ---------------- | ----------------------------- |
| Server port    | `PORT`           | `3000`                        |
| Ollama URL     | `OLLAMA_URL`     | `http://localhost:11434`      |
| Ollama model   | `OLLAMA_MODEL`   | `gemma4:e2b-it-qat`           |
| Memory URL     | `MEMORY_URL`     | `http://127.0.0.1:8000`       |
| Memory on/off  | `MEMORY_ENABLED` | `true`                        |
| Cloud on/off   | `CLOUD_ENABLED`  | `true`                        |
| Gemini model   | `GEMINI_MODEL`   | `gemini-2.5-flash`            |
| Gemini API key | `GEMINI_API_KEY` | _(unset — required for_ `/deep`_)_ |
| TTS on/off     | `TTS_ENABLED`    | `true`                        |
| Piper binary   | `PIPER_PATH`     | `tools/piper/piper.exe`       |
| Voices dir     | `VOICES_DIR`     | `tools/piper/voices`          |
| ffmpeg binary  | `FFMPEG_PATH`    | `ffmpeg` _(from PATH; for_ `pitch`_)_ |
| STT on/off     | `STT_ENABLED`    | `true`                        |
| STT URL        | `STT_URL`        | `http://127.0.0.1:8001`       |
| STT timeout    | `STT_TIMEOUT_MS` | `30000`                       |

> The Gemini API key is read **only** from the environment or a gitignored
> `.env` — never hardcoded, never stored in `config.js`. See
> [Hybrid cloud — `/deep`](#hybrid-cloud--deep-optional).

**Python side**

- [`memory-service/config.py`](./memory-service/config.py): retrieval breadth
  **N** (`DEFAULT_TOP_N`, default 4), data path, collection name, embedding model,
  host/port. The ChromaDB version is pinned in
  [`requirements.txt`](./memory-service/requirements.txt).
- [`stt-service/config.py`](./stt-service/config.py): faster-whisper model size
  (`COUNCIL_STT_MODEL`, default `base`), compute type, beam size, language, and
  host/port (`8001`).

> **"Long-term memory is unavailable" notice in the chat?** The app is running
> but the memory service isn't. Start it (`.\start-all.ps1`, or run `app.py`
> manually) and send your message again. Chat keeps working without it.
