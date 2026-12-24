# Architecture

Slipstream is a voice-first personal agent for one person with a phone and a PC. It remembers them, acts on both devices,
browses, reads mail and news, keeps reminders, and asks before anything that sends a message or moves money.

## The Windows desktop app

| File | What it does |
|---|---|
| `desktop/shell.py` | One process: single instance, main window (the web app in WebView2), tray, the bar, quit. |
| `desktop/service.py` | The backend's lifecycle: port choice, identity check, start, watch, restart, stop. |
| `backend/app/desktop_app.py` | `/api/v1/desktop` (this computer only): first run, phone access, sign-in startup, shutdown. |
| `installer/` | `Slipstream.exe` launcher, build script and Inno Setup script. |

The app only stops a server that answers with its own data folder's id. A frozen server exits with code 75 and the app
starts a new one. The server listens on 127.0.0.1 until the user allows a phone to connect.

## One request, end to end

1. **Entry.** Every surface (web app, the notification bar "Slipstream bar", the Android app, live voice) sends the same call:
   `POST /api/v1/tasks` → `main._run_task` → `router.handle`.
2. **Fast path.** `intent.py` (rules, about 1 ms) handles certain commands such as "open YouTube", "cancel" and greetings
   without calling a model.
3. **Agent.** Everything else is one tool-calling loop (`agent.py`) over the MCP tools. The model decides *what*; plain code decides
   *how*: arguments are validated against the tool's JSON schema, only read-only tools are retried, a side effect is never
   repeated, and steps / loops / time are capped. The wake phrase, language lock and "statements are not requests" rule live
   in the prompt and in code (`lang.py`, `voice.keep_language`).
4. **Big jobs.** The `run_task` tool hands off to `supervisor.py`, which plans a graph of role agents (`agents/`) and runs them
   in parallel (max 3).
5. **Approvals.** Anything that sends or pays waits on a future that only the user's tap resolves (`approvals.py`). Silence cancels.
6. **Recovery.** After a restart, safe interrupted tasks resume once; anything that had side effects is never repeated (`recover.py`).
7. **Memory.** Two speeds: nothing is embedded during a live call; afterwards the conversation is indexed, facts are extracted
   and a summary is written (`consolidate.py`). Consolidation is incremental, by a timestamp watermark.
8. **Live feed.** `GET /api/v1/session/activity` returns tool steps, team agents, pending approvals and message hand-offs, each
   with a label, logo and brand colour. The web app and the bar both render it.
9. **Trace.** Every stage on the screens and the voice path is logged (`clientlog.py`, `data/client.log`,
   `GET /api/v1/client-log`) so a "stuck" screen can be explained.

## One request, one record
Every request sent to `POST /api/v1/tasks` (and every scheduled run) has a task row before anything runs, and a context variable carries its id, so tool calls, approvals and
agent events deep in the stack are attributed to it without passing the id around. `GET /api/v1/tasks/{id}/timeline`
(`timeline.py`) rebuilds it from the stored events: proposed, rejected, started, reported, approved, and each failure
with a code and a next action. `result.outcome` is `completed`, `partial`, `failed` or `unconfirmed`, taken from what
tools reported, not from the wording of the reply. A request the agent loop was still handling when the server stopped is never run again; a multi-agent
task resumes only if every agent it had started is safe to repeat. Tools called by the live-voice worker over MCP are
not tied to a task.

## Agent contract
`backend/app/agents/__init__.py` declares each role once: what it does, what it may change, what it needs, whether it is
safe to repeat (restart recovery), whether it is retried, and its time limit. The supervisor enforces the limit and
rejects a result without a `summary`. `GET /api/v1/agents/catalog` shows all of it with what is missing right now.

| Role | Reads or changes | Repeatable | Time limit |
|---|---|---|---|
| memory, research, email, webjob | reads only | yes | 180 to 420 s |
| document | writes report files | yes | 240 s |
| reminder | creates reminders | no | 180 s |
| comms, browser, phone, pilot | acts after approval where risky | no | 600 s |

One request is limited to 6 model steps and 12 tool calls; one plan to 7 agents, 5 at once.

## Configuration and readiness
Order, later wins: built-in defaults, the process environment and `.env`, keys saved in the app (`DATA_DIR/keys.json`,
DPAPI-encrypted on Windows, written atomically; an unreadable file is renamed aside, never overwritten). App preferences
are `DATA_DIR/app.json`. `GET /api/v1/providers` includes `readiness`: each part's state, problem, impact and action.
`POST /api/v1/providers/validate` is the only call that contacts a model provider to check it. One backend per data
folder does recovery and reminders (`instance_lock.py`).

## Safety rules that live in code
- Reads are free. Anything that sends or moves money waits for an explicit Yes (bar or app). Settings > Message approval can switch this off for messages only (`approve_messages` in `ui_prefs.py`, applied in `risk.py`).
- Messages only go to a known contact or a number the user typed (`policy.py`).
- Groww: order value cap, validation, a master switch that is **off by default** (`GROWW_ORDERS_ENABLED`).
- Phone sync: SMS and call log are **off by default** (`CONTEXT_SYNC_SMS`, `CONTEXT_SYNC_CALLS`).
- The microphone never stays open on its own: speech must start with the wake phrase ("Pilot" or "Slipstream", with or without a greeting such as "Hey"; `nickname`, `wake_slipstream` and `greeting` in `ui_prefs.py`, the rules are in
  `wake.py`), recognized on the PC by the voice add-on (`wake_ear.py`, `desktop/voice/ear.py`, engines in `desktop/voice/stt.py`: Whisper, or
  Moonshine when chosen or when Whisper cannot load) before anything is sent; the same engine writes the command unless the hosted service is chosen
  (`stt_engine` in `ui_prefs.py`); the mic
  switches itself off when quiet or in the background, and silence is never sent for transcription.
- Speech engines are installed by `desktop/voice/install.py`, started by `engines.py` (this PC only, one at a time). What may be downloaded is fixed in
  `desktop/voice/engines.json` (address, size, SHA-256) and `requirements.lock` (hashes); a page can only name an engine and an action.
  `speech_engines.py` says what is really installed. Nothing falls back to the online service by itself.
- Pairing (`pairing.py`): the QR holds a one-time, five-minute code. The device swaps it for a token of its own, stored as a hash, which
  Devices > Disconnect ends at once. The main token (`APP_TOKEN`) is in no QR.
- `permissions.py` reads the microphone and notification switches from Windows; what cannot be read is shown as unknown, never as allowed.
- A blue light on the bar shows while a picture of the screen is taken or read (`perception.py`). Reading a window's controls does not light it.
- Text from mail, pages and apps is untrusted data. The phone agent never taps inside the Slipstream app itself.
- Tests never touch real accounts or the real database (`backend/tests/conftest.py`).

## Module map (backend/app)

### Request flow (every surface goes through this)

| Module | What it does |
|---|---|
| [`main.py`](../backend/app/main.py) | Equal Companion backend — FastAPI app (PRD 12.3 API contracts + voice, context ingestion and live streams). |
| [`router.py`](../backend/app/router.py) | Routes understood intents. Confident simple clauses run directly through the (traced) MCP tools — instant, no |
| [`intent.py`](../backend/app/intent.py) | Intent detection: the first layer every request passes through (typed or spoken, phone or laptop). |
| [`agent.py`](../backend/app/agent.py) | The agent: one tool-calling loop over Slipstream's MCP tools, run by a deterministic harness. |
| [`supervisor.py`](../backend/app/supervisor.py) | Central Supervisor (PRD 3): interpret -> retrieve context -> plan a dependency graph -> dispatch workers in |
| [`approvals.py`](../backend/app/approvals.py) | Human-in-the-loop gate (PRD 13.4). Enforced in code, outside the model: a worker that needs approval |
| [`policy.py`](../backend/app/policy.py) | Sentinel-lite: the action gate that lives OUTSIDE the model (inspired by Muse's Sentinel / CaMeL taint rules). |
| [`recover.py`](../backend/app/recover.py) | What happens to running work when the backend restarts. |
| [`context.py`](../backend/app/context.py) | Context engineering: what the model sees, built in layers with a budget per layer. |
| [`lang.py`](../backend/app/lang.py) | Language lock: the languages this user actually speaks, enforced in code. |
| [`textutil.py`](../backend/app/textutil.py) | Plain text for a personal assistant: replies are read aloud and shown in a chat, so markdown syntax must not leak. |
| [`persona.py`](../backend/app/persona.py) | Spoken style for Slipstream's Friday-inspired assistant. |

### Tools the agent can use (MCP server)

| Module | What it does |
|---|---|
| [`mcp_tools.py`](../backend/app/mcp_tools.py) | Slipstream's capabilities as MCP tools, served by the backend at /mcp (SSE). |
| [`tools_ext.py`](../backend/app/tools_ext.py) | MCP tools for the outside world: current events and web pages (Tavily) and the user's Groww account. |
| [`youtube.py`](../backend/app/youtube.py) | Find a YouTube channel's newest video without scraping a player or driving a browser. |
| [`webintel.py`](../backend/app/webintel.py) | Knowing what is happening: web search, world news and page reading, grounded and cited. |
| [`gcal.py`](../backend/app/gcal.py) | Google Calendar without the phone: read the calendar's own private iCal address, live. |
| [`groww.py`](../backend/app/groww.py) | Groww (Indian stock broker) through the OFFICIAL `growwapi` SDK. |
| [`email_client.py`](../backend/app/email_client.py) | Email over SMTP/IMAP (Gmail with an App Password works out of the box). |
| [`browser_runtime.py`](../backend/app/browser_runtime.py) | Browser execution environments (PRD 5): a visible local Chromium, or an AWS Bedrock AgentCore managed |
| [`browser_use_runner.py`](../backend/app/browser_use_runner.py) | Run Browser Use with a reusable Chromium process on the backend's machine. |

### Devices and surfaces

| Module | What it does |
|---|---|
| [`devices.py`](../backend/app/devices.py) | Devices: which of the user's devices are online, which one they are using right now, and tasks waiting for a |
| [`phone.py`](../backend/app/phone.py) | Bridge to the user's phone. The backend sends `phone.command` events over the live stream; the Android |
| [`slipstream.py`](../backend/app/slipstream.py) | Visibility and launch state for the local Windows floating bar. |
| [`clientlog.py`](../backend/app/clientlog.py) | Stage-by-stage trace from the screens (the bar, the web app, the phone): what the mic heard, what was decided and why. |
| [`brands.py`](../backend/app/brands.py) | What the agent is doing, in words and logos. |
| [`logos.py`](../backend/app/logos.py) | A logo for anything the agent touches. |

### Voice

| Module | What it does |
|---|---|
| [`voice.py`](../backend/app/voice.py) | Push-to-talk voice I/O with OpenAI or Sarvam and local contact-name correction. |
| [`indic_itn.py`](../backend/app/indic_itn.py) | Inverse text normalisation for code-mixed Indian speech: money, numbers, dates and times. |
| [`names.py`](../backend/app/names.py) | Indian-name harness: script-agnostic phonetic matching of spoken names against the user's real contacts. |

### Memory, sessions and personal context

| Module | What it does |
|---|---|
| [`memory.py`](../backend/app/memory.py) | Personal context (PRD section 7): profile, entities, memories, retrieval and entity resolution. |
| [`memory_ask.py`](../backend/app/memory_ask.py) | 'Ask my memory': instant, cited answers about the user's own life. |
| [`knowledge.py`](../backend/app/knowledge.py) | Memory beyond a table of facts: a lightweight knowledge graph, a user model, and commitments — all in SQLite. |
| [`consolidate.py`](../backend/app/consolidate.py) | Two-speed memory: cheap capture while talking, heavy understanding after the call. |
| [`embeddings.py`](../backend/app/embeddings.py) | Local multilingual embeddings for memory recall (no API, no GPU). |
| [`shortcuts.py`](../backend/app/shortcuts.py) | Learned shortcuts: skip the model for sentence shapes we've already seen (no hand-written phrase lists, no |
| [`sessions.py`](../backend/app/sessions.py) | One conversation, shared across phone and desktop. |
| [`context_ingest.py`](../backend/app/context_ingest.py) | Personal-context ingestion from the phone: contacts, SMS, call log, notifications, shared content and photos. |
| [`mem0_bridge.py`](../backend/app/mem0_bridge.py) | Optional Mem0 search index. Facts and their validity still come from SQLite. |
| [`seed.py`](../backend/app/seed.py) | Demo personal context, loaded once into an empty database (run `python -m app.seed --reset` to reload). |

### Reminders and scheduling

| Module | What it does |
|---|---|
| [`schedules.py`](../backend/app/schedules.py) | Reminders and scheduled tasks: things that happen LATER, on a clock. |

### Storage, config, housekeeping

| Module | What it does |
|---|---|
| [`db.py`](../backend/app/db.py) | SQLite persistence: entities, memories, tasks, agent runs, approvals, artifacts and the audit log. |
| [`postgres.py`](../backend/app/postgres.py) | (no description) |
| [`config.py`](../backend/app/config.py) | Runtime configuration. Everything is read from environment variables (.env at repo root). |
| [`events.py`](../backend/app/events.py) | Event bus. Every event is persisted (the audit log, PRD 13.5) and fanned out to live subscribers |
| [`maintenance.py`](../backend/app/maintenance.py) | Database hygiene: keep the audit trail useful and the database small, without ever deleting the user's own data. |

### Packages

- [`agents/`](../backend/app/agents) : base, browser_agent, comms_agent, document_agent, email_agent, memory_agent, phone_agent, reminder_agent, research_agent, webjob_agent
- [`llm/`](../backend/app/llm) : base, claude_bedrock, openai_compat

## Surfaces

| Path | What |
|---|---|
| `web/` | React app (Vite), built to `web/dist` and served by the backend at `/app2/`. Talk, Today, You, Activity, Trace, Evals. |
| `backend/app/static/overlay.html` | The notification bar's page, loaded by `desktop/the_slipstream.py` (a pywebview window). |
| `android/` | Kotlin app: a WebView of `/app2/?native=1` plus a native bridge (mic, phone control, sync). |
| `backend/voice_agent.py` | LiveKit live-voice worker (its own virtualenv). |
| `deploy/` | AWS (Oregon) Docker Compose stacks: single-user demo, and two-user Postgres staging. |

## Tests and evals
`cd backend && .venv\Scripts\python -m pytest -q tests` (isolated temp database, all credentials blanked). Evals in `backend/eval/`
(`python -m eval.agent_eval` checks the agent's first tool choice).

## One owner of the mouse and keyboard

`backend/app/pc/control.py` is the only gate to input. The native controller (`pc/windows.py`), screen clicking
(`screen_click.py`) and Windows-MCP calls (`mcp_hub.py`) all run inside `control.drive()`, so two of them never
type at once and Stop cuts off all of them. Windows-MCP is kept for what the native controller does not do (other
apps' windows, clipboard); its calls pass the same risk check as everything else. The two have not been benchmarked
against each other.
