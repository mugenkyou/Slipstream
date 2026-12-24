<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/public/brand/slipstream-horizontal-dark.svg">
    <img src="web/public/brand/slipstream-horizontal.svg" alt="Slipstream" width="360">
  </picture>
</p>

<h3 align="center">Say it, your PC does it.</h3>

<p align="center">An open-source, Skydive-style voice agent for your Windows PC and Android phone.<br>It runs on your own machine, uses the apps you are already signed in to, and asks before it sends or pays.</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-3D6BFF.svg" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-3D6BFF.svg" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/Android-optional-27C2FF.svg" alt="Android, optional">
  <img src="https://img.shields.io/badge/Python-3.11%2B-0A0E24.svg" alt="Python 3.11 or newer">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#what-to-say">What to say</a> ·
  <a href="#meet-the-pointer">Meet the pointer</a> ·
  <a href="#add-your-keys">Keys</a> ·
  <a href="#safety-and-privacy">Safety</a> ·
  <a href="#more">More</a>
</p>

<p align="center">
  <img src="docs/images/slipstream-on-your-devices.png" alt="The Slipstream app on a laptop and a pizza search on a phone, with app icons around them" width="100%">
</p>

## Why Slipstream

- **One sentence, several actions.** *"Pilot, open YouTube, GitHub and Maps"* opens three windows and tiles them in about two seconds.
- **Your devices, your logins.** Nothing runs on a rented cloud computer, so there is nothing to sign in to again.
- **PC and phone are one agent.** The same sentence can reach your Android phone, with the same memory.
- **It asks first.** Sends, payments and deletions that Slipstream can recognise wait for your Yes, and silence cancels. See the [limits](#safety-and-privacy).
- **Open-ended requests too.** With your own model key: *"summarise my mail"*, *"remind me at 6"*, research and more.

Slipstream is a free, open-source alternative to ChatGPT Skydive for Windows. [How they compare](https://get-slipstream.vercel.app/compare.html).

## Install

**Windows app:** download `Slipstream-Setup-<version>.exe` from [Releases](https://github.com/mugenkyou/Slipstream/releases/latest),
run it, then open **Slipstream** from Start or the Desktop. No Python, Git or terminal. Setup is a few screens inside the app.
There is also a portable ZIP. Both can be built with `installer\build.ps1` ([docs/WINDOWS.md](docs/WINDOWS.md)).

**Ubuntu (early):** a separate app for GNOME, in [`ubuntu/`](ubuntu/README.md). It has been tested in Ubuntu 24.04 containers, not yet on a real desktop.

```bash
git clone https://github.com/mugenkyou/Slipstream
cd Slipstream/ubuntu
./scripts/install.sh --install-sys-deps
```

**Let your coding agent do it** (Claude Code, Codex, Cursor or any agent that can run commands). Paste this:

> Clone https://github.com/mugenkyou/Slipstream and follow the section "If you are a coding agent asked to install Slipstream" in AGENTS.md. Ask me for any key you need, never print keys, and tell me when Slipstream is running.

**Or run it from source** (Windows 10/11, Python 3.11+, Git):

```bat
git clone https://github.com/mugenkyou/Slipstream
cd Slipstream
install.bat
```

It builds the environments, creates your settings file, puts a **Slipstream** icon on your Desktop and starts it. A small island appears at the top centre of your screen (or a round orb, if you choose that in the app). Node.js 20+ is needed only for the full web app.

## What to say

| Say | What happens |
|---|---|
| *Pilot, open YouTube, GitHub and Maps* | three windows open and tile themselves |
| *open the calculator and search 30 plus 44* | the calculator types it and shows **74** |
| *open 4 browsers, top left YouTube, top right GitHub, bottom left ChatGPT, bottom right Instagram* | four windows in exact quarters |
| *move YouTube to the top right* | that window moves there and swaps with the one in the way |
| *minimize*, *maximize* or *restore this window* | does that to the window in front |
| *move this window to the left half* / *to the other monitor* | snaps or carries the window in front |
| *switch to the previous window* | brings the last window back |
| *open Premiere Pro* / *open camera* | opens the installed app, not a website |
| *search pizza on Maps* / *play lo-fi on YouTube* | opens the results |
| *open Zomato on my phone* | your Android phone opens it |

Chain as many as you like in one breath. These commands are handled by plain rules with no model call, so they are quick and work without any key.

<table>
  <tr>
    <td width="50%"><img src="docs/images/02-say-it-once.png" alt="The Slipstream bar on the PC with a typed request: open YouTube, GitHub and Maps"></td>
    <td width="50%"><img src="docs/images/03-every-step-visible.png" alt="The Slipstream bar showing an answer and the step it ran"></td>
  </tr>
</table>

## Meet the pointer

Slipstream is a pointer with a face. Its mood tells you what it is doing, at a glance.

<table align="center">
  <tr>
    <td align="center"><img src="backend/app/static/brand/avatar-idle.svg" width="96" alt="Idle"><br>Idle</td>
    <td align="center"><img src="backend/app/static/brand/avatar-listening.svg" width="96" alt="Listening"><br>Listening</td>
    <td align="center"><img src="backend/app/static/brand/avatar-thinking.svg" width="96" alt="Thinking"><br>Thinking</td>
    <td align="center"><img src="backend/app/static/brand/avatar-working.svg" width="96" alt="Working"><br>Working</td>
  </tr>
  <tr>
    <td align="center"><img src="backend/app/static/brand/avatar-paused.svg" width="96" alt="Paused"><br>Waiting for you</td>
    <td align="center"><img src="backend/app/static/brand/avatar-error.svg" width="96" alt="Error"><br>Error</td>
    <td align="center"><img src="backend/app/static/brand/avatar-done.svg" width="96" alt="Done"><br>Done</td>
    <td></td>
  </tr>
</table>

On Windows the tray icon follows these states. In the app (or from the tray menu) you can also switch on:

- **Use Slipstream cursor everywhere:** your mouse pointer shows the current state. Your own cursors come back when you switch it off or Slipstream closes, even if it is force-closed.
- **Floating companion:** the avatar follows your mouse. Clicks pass through it.
- **Install Slipstream cursor scheme:** adds "Slipstream" to Windows Mouse settings (Windows asks for permission).

All are off until you turn them on.

## Add your keys

Slipstream starts without any key. To let it think and talk, open **Settings → AI and models** (`http://localhost:8080/app2/#settings/ai`), pick the type, paste the key and press **Save & test**. It is checked, saved on this computer only (`backend/data/keys.json`, never committed) and used at once.

| Type | Gives you | Get it |
|---|---|---|
| OpenAI | open-ended requests, the agent team, memory, research, the browser agent | platform.openai.com/api-keys |
| Sarvam | speech to text and text to speech in Telugu, Hindi and English | dashboard.sarvam.ai |
| Tavily | web and news search with sources | app.tavily.com |
| Gmail app password, Calendar address | mail and calendar (optional) | shown in the app |
| Your own type | any OpenAI-compatible server (OpenRouter, Groq, vLLM, LM Studio) | your provider |

## Hands-free voice and desktop control (early)

In the app: **Settings > Voice and audio > Speech recognition > Install** (also a step of the first-run setup). It downloads the engine and its
model, checks every file and tests it; no terminal needed. From a terminal, with the always-listening program:

```bat
powershell -ExecutionPolicy Bypass -File install.ps1 -Voice
desktop\voice\.venv\Scripts\python desktop\voice\daemon.py
```

Then say *"Pilot, ..."* or *"Slipstream, ..."*, with or without "Hey" (change the names in **Settings > Voice and audio**). A speech engine also lets the bar and the web app listen hands-free; without it their microphone is tap-to-talk. Speech is turned into text on this PC (English) by Moonshine; Whisper and your hosted speech service (for Telugu and Hindi) are the other choices in **Settings > Voice and audio > Speech recognition**. Add `--push-to-talk` to keep the microphone off until you press Enter.

Slipstream can also work inside an app (*"in Notepad, write a shopping list"*). To stop it at any moment: press **Stop**, say *"Pilot, stop"*, press **Esc** twice, or move the mouse.

## Safety and privacy

- Sends, purchases and deletions wait for your tap. The rule is enforced in code, not in a prompt. You can switch it off for messages only, in Settings > Message approval (setup asks too; it is on until you turn it off).
- **It does not catch everything.** A send button that does not look like one can slip past, and on Android, typing into
  a field also presses the keyboard's action key, which in some chat apps sends the message without asking.
- **It controls your computer.** It can click, type, open and close apps, read files you ask about and run PowerShell
  after your approval. `PC_CONTROL=0` switches off the Windows-MCP tools. Stop it with **Stop**, **Esc** twice, or by moving the mouse.
- **What leaves your PC:** your requests and the context needed to answer them go to the model provider you chose.
  With **Allow screen reading** on (Settings > AI and models), **pictures of your screen** go there too, including anything visible on it. It is off by default.
- Keys and memory stay on your machine (`.env`, `backend/data`), never in git.
- On a shared network, set `APP_TOKEN` or `HOST=127.0.0.1`. Details are in [docs/WINDOWS.md](docs/WINDOWS.md).

## How it works

```
 bar, web app, phone ──► one backend on your PC (FastAPI)
                          ├─ rules: "open YouTube", "close Notepad"      no model
                          ├─ agent: one tool-calling loop over MCP tools your model
                          ├─ pilot: reads a window, acts, checks         your model
                          └─ approvals, memory, devices                  SQLite
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [computer interaction](docs/architecture/COMPUTER_INTERACTION.md).

## Platforms and requirements

| Platform | Support |
|---|---|
| Windows 11 | main target, used in testing |
| Windows 10 | expected to work, not tested for this release |
| Android | optional companion, built from source |
| Ubuntu | early, separate app in [`ubuntu/`](ubuntu/README.md), installed from source; not yet tested on a real desktop |
| Other Linux | development only: the backend, web app and most tests; no desktop control |
| macOS | not tested |

To run it from source you need Python 3.11+, Git, and Node.js 20+ for the web app. A model key is optional for plain commands.

## Troubleshooting

| Problem | Do this |
|---|---|
| "No language model is connected" | add a key in Settings → AI and models |
| Answers take very long or fail with a limit | pick a faster model, or wait: free tiers have per-minute and daily limits |
| It cannot look at the screen | turn on **Allow screen reading** in Settings > AI and models |
| Port 8080 is busy | set `PORT` in `.env` |
| Code changes do nothing | restart Slipstream; for web changes run `npm run build` in `web` |

More in [docs/WINDOWS.md](docs/WINDOWS.md).

## Development

```bat
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest -q tests
cd ..\web
npm ci
npm run build
```
The tests use no keys and never call a real model. See [CONTRIBUTING.md](CONTRIBUTING.md).

| Folder | What is in it |
|---|---|
| `backend/` | the agent, tools, API and tests |
| `web/` | the React app |
| `desktop/` | the Windows bar, tray and voice |
| `android/` | the Android companion |
| `installer/` | the Windows installer |
| `deploy/` | the optional self-hosted cloud stack |
| `benchmarks/` | real-model checks you run by hand |
| `docs/` | documentation and the website |

## Status and roadmap

This is early software. The last valid computer-use score is 41 of 54 runs on fixture tasks, measured before later fixes
([details](docs/benchmarks/SLIPSTREAM_COMPUTER_USE_BENCHMARK.md)). Next: a full benchmark of the current code, a fuller
progress display, and closing the Android send gap. Known gaps are in the
[reliability report](docs/audits/SLIPSTREAM_CORE_ASSISTANT_RELIABILITY.md).

## More

| Read | For |
|---|---|
| [docs/WINDOWS.md](docs/WINDOWS.md) | install, upgrade, voice, troubleshooting, known limits, uninstall |
| [docs/FAQ.md](docs/FAQ.md) | Skydive alternatives on Windows, speed, privacy, keys |
| [docs/OVERVIEW.md](docs/OVERVIEW.md) | the full product overview |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | how it is built |
| [docs/brand](docs/brand/README.md) | logo, colours and moods |
| [AGENTS.md](AGENTS.md) | setup for coding agents and contributors |
| [docs/README.md](docs/README.md) | index of all documentation |
| [SECURITY.md](SECURITY.md) | reporting a vulnerability |
| [CHANGELOG.md](CHANGELOG.md) | what changed |

Windows 11 is the main supported PC; the Android app is optional.

## License

[MIT](LICENSE): use it, change it, ship it.
