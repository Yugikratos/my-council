# My Council

## Vision

A local-first desktop AI companion app where six Greek-myth personas live on the user's desktop, share a unified persistent memory, are aware of each other, and offer different perspectives on the user's life. Each persona has a distinct personality, voice, and visual design, and remembers everything across sessions. Built for personal use — not commercial. The point is companionship and perspective, not productivity (productivity may come much later).

## Naming

- App name: **My Council**
- Inside the app, the six personas are collectively "the Council" — e.g. "ask the Council," "what does the Council think"
- Name was chosen to be open-ended so personas can be added/swapped later without the name breaking (rejected "Hexad" for locking in at six)
- Repo: `my-council` (public)

## The Six Personas (the Greek Council)

1. **Heracles** — the warrior: blunt, steady, carries deep guilt, frames hard things as labors to finish ("one labor at a time")
2. **Hermes** — the trickster: cocky, witty, sarcastic, fast; finds the clever shortcut and keeps things light
3. **Athena** — the strategist: calm, precise, a little proud; turns problems into plans, values skill over luck
4. **Prometheus** — the mentor: patient, philosophical, wry about his suffering; foresight, believes in humans
5. **Apollo** — the optimist: radiant, encouraging, never gives up on you ("the sun comes up every morning")
6. **Hestia** — the caretaker: warm, gentle, curious; asks if you have eaten and slept, keeps the peace

Each speaks modern plain English (no thee/thou). Inter-member relationships come from myth (Heracles freed Prometheus; Hermes stole Apollo's cattle; Athena guided Heracles), which gives the ensemble real texture. Shared voice rules live in `server/personas/_voice.js`; each member is one file registered in `server/personas/index.js`, with optional `aliases` (e.g. "Hercules") the router also accepts.

### Why Greek myth (decided 2026-12)

Personas were redesigned in v3 as an original Greek mythology council; memory-service/migrate_v3_greek.py migrates older stores.

Why Greek myth: the names are public domain and widely recognised, and a name that carries meaning gives a 4B model something to lean on (research shows anonymised names hurt role-play). Alternatives considered and rejected: **emotions** (single-note advisors); **seven deadly sins** (all-vice cast — role-play fidelity drops as a character's morality drops, and vices give jokes, not perspective); **original invented characters** (names with no meaning); **Indian epic figures** (excellent role fits — Karna, Chanakya, Birbal — but lower global recognition and more religious sensitivity; living deities were ruled out entirely). Heracles endures, Athena plans, so the two serious voices don't overlap.

Migration: older stores are remapped from legacy persona IDs to the Greek ids, and migrated turns are tagged with `legacy_persona`; `server/context.js` then uses the user's words from those turns but never the old reply, so no old voice bleeds into a new member.

## Core Behavior Rules

- All six personas SHARE one unified memory pool — what the user tells one, the others can know
- Each persona is AWARE the other five exist and may reference them (e.g. "Apollo would tell you to push on, but I say rest")
- This creates an "ensemble / council of voices" feel, not six isolated chatbots
- Each persona stays fully in character — voice, tone, worldview, quirks drawn from source material
- Each launch loads ONE persona (random by default) that appears as a desktop avatar
- Personas reference past conversations naturally to create continuity across days

## Voice-First Prompt Constraints (Voice Companion Ready)

To support Text-to-Speech (TTS) integration, the system prompts and context injection follow strict voice constraints to prevent the local LLM from generating unspokable text:
1. **Dialogue Only:** Personas must output *only* spoken dialogue. No physical actions, stage directions, or internal thoughts.
2. **No Narration:** No first-person narration (e.g. no "I laughed", "I took a drink").
3. **No Formatting Characters:** No quotation marks (") or asterisks (*) are allowed in the persona output. They must speak directly.
4. **Snappy Replies:** Replies are constrained to 1-3 sentences maximum (ideal for voice widgets).
5. **Memory Retrieval Safeguards:**
   - **Greeting Filter:** Generic greetings (e.g. "hi", "hey", "sup") are filtered out of memory retrieval entirely to prevent irrelevant past memories from loading into the context.
   - **Semantic Distance Threshold:** A cosine similarity threshold of `0.7` is enforced in `server/memory.js`. Any retrieved memory with a distance higher than `0.7` is dropped as semantically unrelated.
   - **Database-Style Context Injection:** Memories are injected as structured dry logs (e.g. `[DATABASE MEMORY LOGS - User to Heracles: "..."]`), explicitly instructing the LLM to treat them as background facts and never to blurt them out unprompted.
6. **Context Isolation (Conversation Isolation):**
   - Active chat logs sent to the LLM are isolated: the assistant history **only** contains turns between the user and the active persona.
   - User turns addressed to other personas are formatted as a dry background block (`[OBSERVED HISTORY]`) at the top of the prompt.
   - This completely stops semantic leakage (e.g., Apollo answering queries addressed to Heracles) while retaining shared awareness.
7. **Character Reference Constraints:**
   - Personas must not mention other members unless the user explicitly brings them up first, preventing random hyper-fixation.

## Runtime Flow

1. App launches → one persona selected (random) → avatar appears in a corner of the desktop
2. User sends message (text first; voice later)
3. App retrieves relevant past context from the shared memory (ChromaDB, semantic search — not full history)
4. Message + persona system prompt + persona-awareness + retrieved memory → local LLM (Gemma 4 E2B via Ollama)
5. LLM generates in-character response
6. Response displayed (and later spoken via local TTS)
7. Exchange stored back into memory (verbatim)
8. Next launch: different persona, same shared memory

## Tech Stack

- **Local LLM:** Gemma 4 E2B (`gemma4:e2b-it-qat`) via Ollama, with thinking off — daily workhorse, free, runs offline
  - Model files kept on the SSD (C:), because loading from the D: hard disk is slow, run at 4k context length (see VRAM note under Target Hardware)
- **Cloud LLM (optional):** Google Gemini free tier, reached only via the manual `/deep` trigger; one turn at a time, with automatic fallback to local Gemma. Key read from env / a gitignored `.env` only (see Hybrid cloud strategy).
- **Memory:** Local ChromaDB — verbatim storage + semantic retrieval — wrapped by a small local FastAPI service the Node app calls over localhost (see the "Memory engine" decision below). *Not* MemPalace.
- **TTS:** **Piper** (chosen over Coqui) — local, free, a voice matched per persona, optional ffmpeg pitch-shift. **Implemented** (`server/tts.js`); fails soft to text-only.
- **STT (voice input):** **faster-whisper** — local, free, CPU/int8, its own FastAPI service (`stt-service/`, port 8001). **Implemented**; browser mic → `POST /api/transcribe` → proxy (`server/stt.js`), fails soft.
- **Frontend:** Plain HTML/CSS/JS served by Express — no React, no build step. The avatar UI + chat widget are hand-written (React was dropped as unnecessary overhead for a single-window local app).
- **Desktop shell:** Electron (`main.js`) — **implemented** (was TBD). A frameless, transparent, always-on-top window renders the active persona as a draggable desktop companion. It starts the Express server in-process if its port is free, or hooks an already-running one.
- **Backend:** Node.js
- **DB / store:** SQLite + local vector store for conversation persistence (provided by ChromaDB)
- **Version control:** Git + GitHub (public repo: `my-council`)
- **No MCP** in MVP — not needed for local-only build

## Design Decisions & Rationale (the *why*)

### Local-first, build everything locally before any cloud

Start with Gemma running entirely on the machine — zero token cost, full privacy, no rate limits. Only add cloud APIs later, and only if local quality proves insufficient. This lets the user learn what's actually missing from real use instead of guessing.

### Memory: verbatim storage + semantic retrieval (not summarization)

The memory layer stores conversations verbatim and retrieves only the semantically relevant chunks per message. This is the key cost/quality lever: it gives effectively unlimited long-term memory WITHOUT needing a large context window. That's why a small context is fine (we run 4k to keep the 4B model + KV cache within the GTX 1650's 4GB VRAM) — long-term memory lives in the vector store, not in the context window. This also matters if cloud APIs are ever added: retrieving only relevant chunks keeps token usage (and cost) low instead of replaying full history every call.

### Memory engine: ChromaDB directly, not MemPalace (decided)

CLAUDE.md originally named MemPalace. After evaluation we build directly on **ChromaDB** instead. Reasons: (1) MemPalace is designed primarily as an MCP tool for AI clients, not a library to embed inside an app like this; (2) it currently has a critical write-flush bug on recent ChromaDB versions; (3) it is effectively a thin wrapper around ChromaDB, which is what it uses under the hood anyway. The memory *design* from CLAUDE.md is unchanged (one shared pool, verbatim storage, semantic retrieval, persona+timestamp tags) — only the underlying library differs.

Implementation: a small local **Python FastAPI service** (`memory-service/`) wraps a ChromaDB `PersistentClient` and exposes `POST /store`, `POST /retrieve`, `GET /health`. The Node/Express app calls it over localhost (chosen over per-call Python subprocesses so the embedding model + DB client load once, and over Chroma's own server to keep embeddings local in Python). Embeddings use the local all-MiniLM-L6-v2 (ONNX, CPU) — no cloud, and the GPU stays free for Gemma. ChromaDB is pinned to **1.5.9** (its Rust core ships prebuilt Windows wheels — no C++ build tools, unlike the 0.5.x line that needs `chroma-hnswlib`), and persistence is verified by a restart test. Runs on a dedicated **Python 3.12 venv** (the machine's Python 3.14 is too new for ChromaDB's native deps to have prebuilt Windows wheels).

Critical reuse: retrieved memories from other personas are injected as *attributed reference context* (e.g. `In an earlier session, Heracles said: "…"`), never in the assistant role — the same rule that fixed in-session voice-bleed (`server/context.js`), so the memory layer cannot reintroduce that bug.

### Shared memory + inter-persona awareness is the differentiator

Closest existing projects: Mimir's Memory Hub (multi-character, but SEPARATE memory per character), Open-LLM-VTuber (avatar + memory, single-character focus), PersonAi (multi-persona, no shared memory layer). My Council's unique combination = one shared memory pool across all personas + personas aware of each other + desktop avatar presence. Study those repos for architecture patterns, but the shared-memory-with-awareness design is the original part.

### Hybrid cloud strategy (first slice implemented)

The intended tiering:

- Gemma 4 E2B (local) handles the bulk of daily conversation — free
- Gemini free tier as a no-cost quality booster when local falls short (note: Gemini Pro web subscription does NOT include API; only the separate free API tier does)
- Claude API only for rare deep/complex moments — pay-per-token, used sparingly
- Open question the user is leaning toward: possibly drop Claude entirely to avoid any spend, running local + Gemini free only. Decide after living with local-only.
- Cost note that drove this: full Sonnet replaying history daily for a 30-min chat would run ~$30–60/mo (over budget); hybrid keeps it near-free.

**Status (implemented):** a manual **`/deep`** trigger now routes a single turn to the Gemini free tier (`server/cloud.js`), with automatic fallback to local Gemma on *any* failure (no key, rate limit, network, auth). Same persona, same memory, same voice rules — only the model behind that one reply is stronger, and the exchange is stored to memory like any other. Security posture: the key is read only from env / a gitignored `.env`, sent only to Google's official HTTPS endpoint via a request header, and never logged, returned, or shown in the UI. Claude is **not** wired in yet (leaning toward local + Gemini-free only). Still manual-only — auto-routing when local quality is low is a future step. See README → "Hybrid cloud — `/deep`".

### Per-persona model assignment (future idea)

Eventually each persona could map to a different model tier matching their character — a "wiser" persona gets a stronger model, a "simpler/goofier" one gets a lighter/cheaper model. Optimizes both experience and cost. Parked for later; not in MVP.

### Avatars

- Original character designs of the Greek figures, anime-inspired illustration style
- Avatar sits in a corner of the desktop (pixelated or anime style both acceptable)
- Start static or minimal idle animation; richer talking-sync animation is Phase 2
- Don't over-invest in animation before the core chat + memory loop works
- **Status (implemented):** per-persona portraits (`public/avatars/<id>.png`) render in the Electron widget via `public/avatar.js` (`AvatarManager`). They fade-swap on persona switch and pulse while a reply is generating — with a distinct pulse for `/deep` cloud turns. The window is frameless/transparent/always-on-top, the avatar is drag-to-move, and 💬 collapses/expands the chat panel.
- **Status (implemented — animated states):** `AvatarManager` now swaps to per-persona animated GIFs by state: `<id>-thinking.gif` while a reply is generating, `<id>-talking.gif` while TTS audio is playing, falling back to the static `<id>.png` when idle. It also supports explicit emotion poses (`<id>-<emotion>.gif`) via `setEmotion()`. Each load preloads in memory (no white flash) and cascades to the next-best asset if a GIF is missing, so a persona with only a base PNG still works. Finer lip-sync remains Phase 2.

### Voices

- Free local TTS only (no paid voice services, no licensing of real VA voices)
- Match each persona's vibe as closely as possible via voice selection + pitch/speed tweaks (e.g. deep/gravelly for Heracles, quick/bright for Hermes, cool British for Athena, warm for Hestia)
- Accepted tradeoff: not the authentic voice-actor voices, but character-appropriate and free
- **Status (implemented):** local **Piper** TTS speaks each reply (`server/tts.js`), with a per-persona voice map in `server/config.js` (`tts.voices`) tuning `length_scale`, `noise_scale`/`noise_w`, and `pitch`. Pitch shifting uses optional ffmpeg as a post-pass. Everything fails soft — no `piper.exe`/voices or no ffmpeg just degrades to text or un-shifted audio, never an error. Synthesis is CPU-side so the GPU stays free for Gemma. The client queues and plays clips via `public/voice.js`, which also drives the talking-state avatar swap. See README → "Local TTS — Piper".

### Voice input (STT — implemented)

- The mirror of TTS: a local **faster-whisper** service (`stt-service/`, port 8001, CPU/int8) transcribes microphone audio. The browser records via `MediaRecorder` (`public/mic.js`), uploads to the Node app (`POST /api/transcribe`), which proxies to the Python service through `server/stt.js` — the browser never hits Python directly, mirroring the memory path.
- UX is a mic toggle with **silence detection** and continuous (always-on) listening: it auto-stops after a silence window, transcribes, submits the turn, and resumes listening when the persona finishes speaking. It coordinates with `voice.js`/`app.js` so it never records while the AI is generating or speaking. Fails soft end-to-end (denied mic, empty/short audio, or a down service just shows a notice; chat is unaffected).
- This advances the Phase 2 "Voice input / wake word" item (voice input done; wake word still future).

## Target Hardware (dev + runtime machine)

- ASUS laptop, Windows 11 Home, PowerShell
- CPU: Intel i7-9750H (6 cores / 12 threads)
- RAM: 16GB
- GPU: NVIDIA GTX 1650, 4GB VRAM — **the binding constraint**; models that don't fit spill to CPU/RAM. Gemma 4 E2B (4.3GB download) was chosen on 2026-12-20 over Gemma 3 4B, Qwen3.5 4B and Bonsai 2 9B after a local test: only ~38% of it sat on the GPU, yet it ran at ~43 tokens/s against ~16 for Gemma 3 4B. Keep the 4k context.
- Storage: C: SSD, tight (~30GB free; use for the Ollama model only); D: HDD, ~440GB free (repo, node_modules)
- Expectation: responses stream at a readable pace, not instant. Fine for conversation. Drop to a ~1B model only if 4B feels too slow.

## Development Environment

- VS Code with Claude Code on Windows / PowerShell
- All build guidance assumes this setup
- Note: Ollama's "Launch Claude Code" feature points Claude Code at a LOCAL model — do NOT use it for building. Build with real Claude Code (cloud Claude) for code quality; Gemma is only the app's runtime brain, never the code-writing brain.

## MVP Scope (build in this order)

All seven MVP steps are done — the local chat + shared-memory loop, the desktop widget, and local TTS all ship. Voice input (STT) and animated avatar states, originally Phase 2, also landed early (see below).

1. ✅ Project scaffolding
2. ✅ Single persona chatting end-to-end through Ollama (text only)
3. ✅ Persona system prompts for all six
4. ✅ Shared memory integration (ChromaDB — shared pool + retrieval; see "Memory engine" decision)
5. ✅ Persona switching
6. ✅ Desktop avatar rendering — static portraits + minimal idle/talking pulse, in an Electron widget
7. ✅ Local TTS per persona — Piper, per-persona voices + ffmpeg pitch (see "Voices" above)

## v2 Enterprise Architecture (Implemented)

The v2 upgrade brings enterprise-grade systems engineering to the local multi-agent architecture across four core pillars:

### 1. ChromaDB Partitioned Memory ("RBAC")
- **Schema:** Transitioned from flat storage to primitive metadata tags: `source` ("user"|"consolidation"), `target` ("<persona_id>"|"all"), `visibility` ("private"|"public"), `memory_type` ("raw_turn"|"consolidated_fact"), `schema_version: 2`. (Arrays like `access_groups` are strictly avoided due to ChromaDB primitive-only metadata constraints).
- **Hard Index Filtering:** Vector retrieval uses native boolean filtering:
  `{"$or": [{"visibility": {"$eq": "public"}}, {"target": {"$eq": requester_persona}}, {"target": {"$eq": "all"}}]}`
  Eliminating cross-persona data bleed and "telepathy".
- **Live Chat Write-Time Rules:** 1-on-1 mode defaults to `visibility: "private"`, `target: "<persona_id>"`. Council (Auto) mode sets `visibility: "public"`.
- **Migration:** Backfilled all legacy entries via `memory-service/migrate_v2.py`.

### 2. Three-Tier Zero-VRAM Semantic Router
- **Constraint:** GTX 1650 (4GB VRAM) cannot support a second quantized LLM without severe paging thrash.
- **Tier 1 (Lexical Parser, `server/router.js`):** Regex scan (<1ms) for `@heracles`, `@hermes`, vocatives (*"Hey Hermes,"*, *"Athena: ..."*), and directives (*"Ask Athena"*, *"What would Apollo think"*). Names and aliases (e.g. *"Hercules"*) come from the persona registry, never a hard-coded list.
- **Tier 2 (In-Memory Semantic Router, `memory-service/router.py`):** Reuses the already-loaded `all-MiniLM-L6-v2` ONNX embedding model to compute cosine similarity against pre-computed persona anchor matrices in <15ms on CPU with 0MB extra VRAM.
- **Tier 3 (Sticky Speaker Inertia):** Short follow-ups (< 4 words, e.g. *"Why?"*, *"Tell me more"*) or low-confidence matches (< 0.35) stick to the active speaker, preventing conversational whiplash.
- **UI Integration:** "⚡ Council" auto-route button in header picker; emits `{ type: "route", personaId, displayName }` to dynamically update avatar and theme.

### Council mode — all six answer (`server/council.js`)
- **Trigger:** only when the user addresses the Council ("Council, ...", "@council", "ask the Council", or the same spoken without the comma), whichever member is selected. Everything else still gets one member. `/deep` is ignored here, to protect the Gemini free-tier limit.
- **Isolation:** members are prompted one after another and never see each other's replies from that turn, so no voice bleed. The cost: they can't rebut each other directly.
- **Distinct verdicts:** each persona file has a `councilAngle`, and `openingRule()` picks how the answer should start from the type of question. Keep sample answers OUT of that prompt: Gemma 4 E2B copied one into about a quarter of its replies.
- **Speech:** one utterance for the whole turn, each clip tagged with its `personaId`. The client switches avatar and theme when a clip *plays*, not when its text arrives.
- **Memory:** stored once as a public turn (`persona_id: "council"`, `target: "all"`), so six copies can't crowd out retrieval.

### 3. Pipeline Streaming (Sentence-Chunking & FIFO Piper Queue)
- **Real-Time Token Chunker (`server/sentence-streamer.js`):** Emits complete sentences mid-stream with lookbehind guards against abbreviations (`Mr.`, `Dr.`, `vs.`, `e.g.`), decimals (`3.14`), and ellipsis (`...`). Enforces a `>= 20 char` minimum threshold so short interjections (*"Hmm."*, *"Wait."*) merge into the next clause.
- **Single-Worker FIFO Pipeline (`server/tts-pipeline.js`):** Locks Piper synthesis concurrency to 1 to preserve CPU headroom for token generation on the Intel i7-9750H. Audio segment 0 is synthesized and delivered to the client while the LLM is drafting subsequent sentences, reducing Time-To-First-Audio (TTFA) by ~60%.
- **Client Playback Sync (`public/voice.js`):** Audio events are progressively received and played sequentially while generating.

### 4. Sleep Cycle Consolidation ETL (Background Distillation)
- **Extraction & Distillation (`memory-service/consolidator.py`):** Background job processes micro-batches ($\le 10$) of unconsolidated `raw_turn` records, calling the app's local Ollama model (`format: "json"`) to crystallize biographical facts, skills, and preferences while discarding transient banter.
- **Semantic Deduplication:** Checks existing `consolidated_fact` entries in ChromaDB (skips insertion if cosine distance < 0.15).
- **Archival & Pruning:** Appends processed turns to `memory-service/chroma-data/raw_turns_archive.jsonl` (never losing raw history) and deletes them from active ChromaDB vector storage to keep vector search dense and fast.
- **Idle Daemon & Instant Preemption (`server/idle-detector.js`):** Runs after 5 minutes of inactivity. If a user message arrives at `/api/chat`, `idleDetector.preempt()` calls `POST /consolidate/abort`, terminating Ollama streaming immediately to free the GPU for live conversation.

## Phase 2 (later)

- Richer avatar animations, talking sync — **partially done:** per-state thinking/talking GIFs and emotion poses ship (see "Avatars" above); finer lip-sync still open
- Voice input / wake word — **voice input done** (local faster-whisper STT + mic toggle with silence detection; see "Voice input" above); wake word still open
- Mood tracking across personas
- Multi-persona group conversations — **first slice done:** Council mode (all six answer one question). Members replying to each other is still open
- Optional cloud tier — **first slice done:** manual `/deep` → Gemini free tier (see Hybrid cloud strategy above). Still open: a Claude tier, and auto-routing instead of the manual trigger
- Per-persona model assignment
- Persona customization UI

## Estimated Effort

Medium complexity. Core building blocks already exist (Ollama, ChromaDB, local TTS, Electron). Main work is wiring them together + avatar UI + shared-memory/awareness logic. Rough estimate: ~2–3 weeks focused for a solid MVP (chat, memory, persona switching, basic animation), then ~1 month of polish and consistency tuning.

## Explicitly NOT doing yet

- No MCP (not needed for local MVP)
- No productivity/task features yet — companion experience first

> Note: "fully local first" held — local chat + shared memory shipped before any cloud was wired. Cloud is now an *optional opt-in* layer (manual `/deep` → Gemini free), never a dependency: with no key set, the app runs 100% local.
