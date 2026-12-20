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
  <img src="docs/images/01-one-voice-every-device.png" alt="A laptop playing a YouTube video and a phone showing a Zomato pizza search, side by side" width="100%">
</p>

## Why Slipstream

- **One sentence, several actions.** *"Hey Slipstream, open YouTube, GitHub and Maps"* opens three windows and tiles them in about two seconds.
- **Your devices, your logins.** Nothing runs on a rented cloud computer, so there is nothing to sign in to again.
- **PC and phone are one agent.** The same sentence can reach your Android phone, with the same memory.
- **It asks first.** Anything that sends a message or moves money waits for your Yes. Silence cancels.
- **Open-ended requests too.** With your own model key: *"summarise my mail"*, *"remind me at 6"*, research and more.

Slipstream is an alternative to ChatGPT Skydive for Windows (Skydive is macOS only).

## Install

**The desktop app:** run `SlipstreamSetup-<version>.exe`, then open **Slipstream** from Start or the Desktop. No Python,
Git or terminal. Setup is a few screens inside the app. Build the installer with `installer\build.ps1`
([docs/WINDOWS.md](docs/WINDOWS.md)).

**Let your coding agent do it** (Claude Code, Codex, Cursor or any agent that can run commands). Paste this:

> Clone https://github.com/mugenkyou/Slipstream and follow the section "If you are a coding agent asked to install Slipstream" in AGENTS.md. Ask me for any key you need, never print keys, and tell me when Slipstream is running.

**Or do it yourself** (Windows 10/11, Python 3.11+, Git):

```bat
git clone https://github.com/mugenkyou/Slipstream
cd Slipstream
install.bat
```

It builds the environments, creates your settings file, puts a **Slipstream** icon on your Desktop and starts it. A small island appears at the top centre of your screen (or a round orb, if you choose that in the app). Node.js 20+ is needed only for the full web app.

## What to say

| Say | What happens |
|---|---|
| *Hey Slipstream, open YouTube, GitHub and Maps* | three windows open and tile themselves |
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
    <td width="50%"><img src="docs/images/02-say-it-once.png" alt="The Slipstream bar opening on the PC with the spoken request"></td>
    <td width="50%"><img src="docs/images/03-every-step-visible.png" alt="The bar showing live steps and an answer while the phone searches Zomato"></td>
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

```bat
powershell -ExecutionPolicy Bypass -File install.ps1 -Voice
desktop\voice\.venv\Scripts\python desktop\voice\daemon.py
```

Then say *"Hey Slipstream, ..."*. Speech is turned into text on this PC (English). Add `--push-to-talk` to keep the microphone off until you press Enter.

Slipstream can also work inside an app (*"in Notepad, write a shopping list"*). To stop it at any moment: press **Stop**, say *"Hey Slipstream, stop"*, press **Esc** twice, or move the mouse.

## Safety and privacy

- Sends, purchases and deletions wait for your tap. The rule is enforced in code, not in a prompt.
- Keys and memory stay on your machine (`.env`, `backend/data`), never in git.
- On a shared network, set `APP_TOKEN` or `HOST=127.0.0.1`. Details are in [docs/WINDOWS.md](docs/WINDOWS.md).

## More

| Read | For |
|---|---|
| [docs/WINDOWS.md](docs/WINDOWS.md) | install, upgrade, voice, troubleshooting, known limits, uninstall |
| [docs/FAQ.md](docs/FAQ.md) | Skydive alternatives on Windows, speed, privacy, keys |
| [docs/OVERVIEW.md](docs/OVERVIEW.md) | the full product overview |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | how it is built |
| [docs/brand](docs/brand/README.md) | logo, colours and moods |
| [AGENTS.md](AGENTS.md) | setup for coding agents and contributors |

Windows 11 is the main supported PC; the Android app is optional.

## License

[MIT](LICENSE): use it, change it, ship it.
