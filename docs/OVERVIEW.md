# Slipstream: a peer-to-peer agent harness

**One private agent whose peers are your own devices.** Your phone, your PC and any laptop you add are equal peers of the same agent: each can ask
it things, and it can act on each of them, because they are the devices you are already signed in on. Scan one QR and a new device joins the same agent
and the same memory. Inside the harness a supervisor runs a team of role agents in parallel. It speaks Telugu, Hindi and English (mixed in one
sentence), remembers you, reads mail and the news, keeps reminders, and **asks before it sends anything or moves money.**

Built by Sachin Patel.

> Architecture: [docs/ARCHITECTURE.md](ARCHITECTURE.md)

## See it

<p align="center">
  <img src="docs/images/01-one-voice-every-device.png" alt="A laptop playing a YouTube video and a phone showing a Zomato pizza search, side by side, with app icons around them" width="100%">
</p>

**One sentence, every device.** Say it once, in Telugu, Hindi or English: *"play MrBeast on YouTube on my PC, and search pizza on Zomato on my phone."* YouTube plays on the laptop while Zomato opens on the phone, because both are devices you already own and are signed in on.

<table>
  <tr>
    <td width="50%"><img src="docs/images/02-say-it-once.png" alt="The Slipstream bar opening on the PC with the spoken request"></td>
    <td width="50%"><img src="docs/images/03-every-step-visible.png" alt="The bar showing live steps and an answer while the phone searches Zomato"></td>
  </tr>
  <tr>
    <td valign="top"><b>The bar opens where you are.</b> On the PC, a small always-on-top bar takes the request by voice or text.</td>
    <td valign="top"><b>Every step is visible.</b> You see what it is doing, with sources, while the phone works at the same time.</td>
  </tr>
</table>

<p align="center">
  <img src="docs/images/04-floating-bubble.png" alt="A phone with a purple floating head over a dark screen" width="75%">
</p>

**On Android, a floating head stays over any app.** Hold it to talk, tap to mute. Anything that sends a message or moves money still waits for your explicit Yes.

## What problem it solves

Most "computer-use" agents rent you a cloud machine (a VM). Every site you want them to use needs a fresh login and logout inside that VM,
your data sits on someone else's computer, and it is one more machine to pay for and trust.

Slipstream does the opposite: **the agent works on the devices you already own**, where you are already signed in. Your phone is controlled
through an Android accessibility service, your PC through your own browser. Nothing has to be logged in again, and your data stays on
your devices and your server. Anything risky waits for your tap.

## What it does

| | |
|---|---|
| **Voice, in your language** | Sarvam speech-to-text and text-to-speech. A language lock keeps Telugu from drifting into another language. Say "Hey Pilot" (you can change the name) so it only acts on speech meant for it. |
| **Notification bar** | On the PC, "Slipstream bar" is a small always-on-top bar. On the phone, a floating head stays over every app: **hold it 3 seconds** and it buzzes, glows purple, says hello and listens; **tap** to mute or unmute. |
| **Live steps** | Every step the agent takes shows up with the site's own logo, so you can see what it is doing. |
| **Memory** | Facts you tell it, your calendar and conversation summaries. It updates by itself after you stop talking, on demand, or every night. Ask it in the You page or by voice. |
| **Tools over MCP** | 49 tools: mail, web and news, Groww, calendar, reminders, phone and PC. The model decides *what*; plain code decides *how* (validated arguments, safe retries, limits). |
| **Approvals in code** | Sending a message or placing a Groww order waits for an explicit Yes. Silence cancels. This is enforced in code, not in a prompt. |
| **Reminders and scheduled tasks** | "Remind me at 6", "move it to 6:15", "every morning summarize my mail". Tasks are run by the agent at the time. |
| **One link, many devices** | Slipstream shows a QR code under Settings > Desktop and devices. Scan it from any phone or laptop and it joins the same agent and the same memory. |
| **Your choice of engine** | Each part (language model, speech, memory, browser) can run on an API or on your own server. See [Providers](#providers-and-what-is-honest). |

## How one request flows

```
voice or text  ->  speech to text  ->  router (rules, ~1 ms, no model)  --certain command-->  done
                                            |
                                            v
                                  agent loop (one tool-calling loop over the MCP tools)
                                            |
                       reads run freely (in parallel)   |   sends and payments -> approval card -> your tap
                                            |
                                  answer spoken + steps shown on every surface
```

1. Every surface (web, PC bar, phone, voice) sends the same request to one harness.
2. A rule-based router handles certain commands ("open YouTube", "cancel") with no model.
3. Everything else is one tool-calling loop. Big jobs go to a supervisor that plans a small team of role agents.
4. Memory is two-speed: nothing is embedded during a live call; after the call it is indexed, summarised and acted on.
5. If the server restarts, safe interrupted tasks resume once; anything that had side effects is never repeated.

One measured request took about 8 seconds (model 1.8 s, two tools in parallel 3.0 s, answer 3.0 s). Live voice takes roughly 7 to 8 seconds from end of speech to first audio.

## Connect a phone or another computer

In Slipstream on the PC, open Settings > Desktop and devices. It shows a QR code that works once, for five minutes. The phone gets access of its own, which you can end under "Devices with access". Scan it:

- the phone page opens **Slipstream in the browser** right away, or
- install the Android app and tap **connect**, which saves the server address in the app (`slipstream://pair?server=...`).

A second phone or laptop scans the same code. All devices share one agent and one memory.

## Safety rules

- Reads are free. Anything that sends a message or moves money waits for your explicit Yes.
- Groww orders are **off by default** (`GROWW_ORDERS_ENABLED=0`), capped per order, and still need your tap.
- Privacy defaults: SMS and call-log sync are off. Text found in mail or web pages is treated as untrusted and cannot become an instruction.
- Tests never touch real accounts or the real database: every credential is blanked and the data folder is temporary.
- Keys live only in your `.env` (gitignored). Never commit it.

## Providers, and what is honest

| Part | Runs today | Can also run on |
|---|---|---|
| Language model | OpenAI (`gpt-6-luna`) | AWS Bedrock; any OpenAI-compatible server such as vLLM (`COMPAT_BASE_URL`) |
| Speech | Sarvam (`saaras:v4`, `bulbul:v4-flash`) | OpenAI; self-hosted speech is **planned, not built** |
| Memory | Local SQLite with full-text and on-device embeddings | Postgres (staging only), optional Mem0 index |
| Browser | Your PC's Chromium | AWS AgentCore (managed) |
| Phone and PC control | Android accessibility service; on Windows, Windows-MCP (open apps, read and click any window) | on your own devices only; PC changes (files, registry, PowerShell) ask first |

There is no GPU in the project's cloud account yet, so self-hosted models are the layer's design, not something running today.

## Run it (Windows)

```bat
:: backend  (http://127.0.0.1:8080)
cd backend
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
copy ..\.env.example ..\.env            :: then add your own keys; never commit .env
.venv\Scripts\python -m app.main

:: web app (served by the backend after a build)
cd web && npm install && npm run build

:: everything at once: LiveKit, backend, voice agent, the PC bar
start_slipstream.bat
```

Settings come from the repo-root `.env`. Keys: OpenAI (language model), Sarvam (speech), Tavily (search), a Gmail app password, and optionally
Groww and a Google Calendar iCal address. See [.env.example](../.env.example). Check a Groww connection (read-only) with `backend\groww_check.py`.

**Android:** `android/` builds a debug APK (`gradlew assembleDebug`); the server also serves it at `/download/slipstream.apk`.

**Cloud demo:** `deploy/publish.py --host <ip>` uploads and starts the Docker stack on an EC2 VM (the event account allows Oregon only).

## Tests

```bat
cd backend
.venv\Scripts\python -m pytest -q tests
```

153 tests, on a temporary database with every credential blanked. Evals for memory, red-team prompts, intent routing and agent decisions live in [backend/eval/](../backend/eval).

## Tech stack

Python 3.11, FastAPI and asyncio &middot; MCP tools &middot; SQLite (FTS5) &middot; React and Vite &middot; Kotlin (Android, WebView and a native bridge) &middot;
pywebview (PC bar) &middot; LiveKit (live voice) &middot; OpenAI, Sarvam, Tavily, Groww API, Gmail, Google Calendar (iCal).

## Layout

| Path | What |
|---|---|
| [backend/](../backend) | FastAPI backend: agent, tools (MCP), memory, voice, devices, scheduling, home page and QR pairing |
| [web/](../web) | React app served at `/app2/` |
| [desktop/](../desktop) | "Slipstream bar", the always-on-top PC notification bar |
| [android/](../android) | Kotlin app: WebView, native bridge, floating head, phone hands |
| [deploy/](../deploy) | AWS Docker stacks |
| [docs/](.) | [Architecture and module map](ARCHITECTURE.md), pitch deck |

Read [AGENTS.md](../AGENTS.md) for the working notes (run commands, gotchas, what is verified and what is not).

## Status

Working and tested: the agent harness, live steps and logos, language lock, reminders and scheduled tasks, memory updates, Groww reads, Tavily news,
Gmail, restart recovery, QR pairing, the phone's floating head. Not done yet: a PC access token (anyone on your network can open the PC app),
per-user accounts, self-hosted speech and models, and calendar editing for Google Calendar (it is read-only).
