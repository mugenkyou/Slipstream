# Slipstream on Windows: install, run, fix, remove

## The desktop app (installer)

For using Slipstream: run `Slipstream-Setup-<version>.exe` from [Releases](https://github.com/mugenkyou/Slipstream/releases/latest). It needs Windows 10 (1809) or 11, 64-bit, and no Python, Git,
Node or administrator rights. A microphone is needed only for voice.

| What | How |
|---|---|
| Open | Start menu or Desktop **Slipstream**, or click the tray icon |
| First run | a setup window: your profile, message approval (on unless you turn it off), voice engine and microphone test, AI provider key (optional), permissions, start-on-sign-in, phone access |
| Minimise | goes to the taskbar and keeps running |
| Close | stays in the system tray |
| Quit completely | tray icon (right-click) > **Quit Slipstream**, or Settings > Desktop and devices |
| Start when you sign in | setup, Settings > Desktop and devices, or the tray menu. It starts in the tray with no window. Switching it off in Task Manager is respected |
| Connect a phone | tick **Let my Android phone connect**, then scan the QR in Settings > Desktop and devices |
| Keep or hide the bar | Settings > Desktop and devices > Slipstream bar: **Keep Slipstream Island running** (on at first). Its X hides only the bar |
| Update | Settings > About > **Check for updates**. It asks before it downloads and again before it installs |
| Upgrade or repair by hand | run the newest installer; keys, memory and settings are kept |
| Uninstall | Windows Settings > Apps > Slipstream. It asks whether to delete your data; the default is to keep it |

`Slipstream-Portable-<version>.zip` is the same program without installing: unzip it to a short path and open `Slipstream.exe`. It adds
no shortcuts, and uses the same data folder as an installed copy.

The program is in `%LOCALAPPDATA%\Programs\Slipstream`. Your data is in `%LOCALAPPDATA%\Slipstream` (database, keys,
logs; an optional `.env` there overrides settings). Saved API keys are encrypted for your Windows user (DPAPI).
The installer is not code-signed, so SmartScreen may show "Windows protected your PC": **More info > Run anyway**.

Speech engines are installed from inside the app: setup offers to download Whisper, and Moonshine is under Settings > Voice and audio > Speech recognition.
They go to `%LOCALAPPDATA%\Slipstream\data\voice` and need about 700 MB in all.

Not in the installer: the always-listening program (`desktop/voice/daemon.py`, below, from a source checkout), the LiveKit live-call server
and a bundled Chromium (browser tasks use your Windows default browser). PC control downloads Windows-MCP the first time it starts.

### Build the installer

On a machine with `uv`, Node 20+ and Inno Setup 6 (`winget install JRSoftware.InnoSetup`):

```bat
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

The results are in `installer\out`: `Slipstream-Setup-<version>.exe`, `Slipstream-Portable-<version>.zip` and `SHA256SUMS.txt`. Only files
git tracks go in. Inno Setup rather than MSIX: an MSIX must be signed to
install at all, blocks writes beside the program and virtualises the startup registry key.

### Release it

`installer\verify.ps1 -Dir installer\out -Full` installs the build for real and checks starting, settings, voice, PC control, upgrading,
uninstalling and the portable copy. It refuses to run on a PC that already has Slipstream or its data.

`.github/workflows/windows-release.yml` does the same on clean machines: push a branch named `release/...` to try it. To publish, set the
version in `backend/app/desktop_app.py` and `web/package.json` (and its lock file), write `docs/releases/v<version>.md`, and push the tag `v<version>`. The
release is published only if every test and check passes.

### Check it on a real PC

1. Install with Desktop shortcut on. Start menu and Desktop show **Slipstream**; the setup window opens, no terminal.
2. Finish setup with "start on sign-in" = yes. Task Manager > Startup apps lists **Slipstream**.
3. Close the window: the tray icon stays. Click it: the window returns. Open the shortcut again: no second copy.
4. In Task Manager end the `python.exe` running `app.main`: a notification appears and the app recovers.
5. Tray > Quit: no `python` or `pythonw` from the Slipstream folder remains (other Python programs are untouched).
6. Sign out and in: only the tray icon appears. Disable it in Task Manager, open the app: it stays disabled.
7. Tick phone access, allow the firewall prompt, scan the QR with the phone.
8. Settings > About > Check for updates finds a newer release, downloads it, and after **Install and restart** the app is back by itself with
   the new version, your keys and memory.
9. Run the installer again (memory and keys remain), then uninstall and choose **No** (data folder remains).

## Source install (developers)

Windows 10 or 11, Python 3.11 or newer, Git. Node.js 20+ builds the web app.

## Install, upgrade, uninstall from source

```bat
powershell -ExecutionPolicy Bypass -File install.ps1            :: add -Voice for hands-free voice
git pull && powershell -ExecutionPolicy Bypass -File install.ps1 :: upgrade (quit Slipstream first)
powershell -ExecutionPolicy Bypass -File uninstall.ps1          :: keeps .env, memory and data
```

`-NoShortcut` and `-NoStart` skip the Desktop shortcut and the launch. `uninstall.ps1 -RemoveData` also deletes your
keys, memory and voiceprint, after you type `DELETE`. To back up, copy `.env` and `backend\data`. API keys saved in the app
are encrypted for this Windows user, so on another PC or account enter them again.

### Updates

The installed app looks at this repository's GitHub releases once a day and tells you about a newer stable version. You download and
install it from Settings > About. The file must come from this repository's release, match the size and SHA-256 the release states, be a
Slipstream installer of that version and, once the app is signed, carry the same publisher's signature. Until then a checksum only proves
that the file is the one on GitHub, not who made it. The installer closes Slipstream, moves the old program aside, and opens the new one;
if it fails, the old one is put back. The log is `update.log` in the data folder. The portable copy and a source checkout only link to the
download. Nothing can be found while the repository is private.

## Voice

In the app, calling "Pilot" or "Slipstream" (with or without "Hey") needs a speech engine on the PC: Settings > Voice and audio > Speech recognition. From then on the microphone
opens by itself, also while the bar is hidden or minimised, and sound is only checked on this PC until the name is heard. To switch it
off: Settings > Voice and audio > the wake name switch. The microphone button on the bar mutes it until Slipstream is restarted.

From a source checkout there is also a separate program: run `desktop\voice\.venv\Scripts\python desktop\voice\daemon.py` while Slipstream is running.

| Want | Do |
|---|---|
| Speak a request | "Pilot, ..." or "Slipstream, ..." (change the names in Settings > Voice and audio) |
| Interrupt a reply | start with the name, or say "stop" |
| Microphone off until you ask | `--push-to-talk` |
| Answer only your voice | `--enroll` once; `--forget-voice` removes it |
| Natural voice | set `VOICE_TTS=kokoro`. It is slow on a CPU: about 3 s for each second of speech |

Speech is recognised on this PC. The speech and Voice ID models download on first use and are checked against a
pinned SHA-256. Voice ID is a convenience filter, not a password: a recording of you can pass it, and it never
approves anything. Hindi and Telugu (`VOICE_LANGUAGE=hi` or `te`) are untested.

**Microphone problems:** allow desktop apps under Settings > Privacy & security > Microphone. If it misses quiet
speech, lower `VOICE_THRESHOLD` (default 0.012); if noise triggers it, raise it.

## Desktop control and safety

Slipstream can work inside apps. One part of it owns the mouse and keyboard at a time.

- **Stop:** the Stop button (web app, bar, phone notification), "Pilot, stop", pressing Esc twice, or moving
  the mouse while it is about to click.
- Sending, buying and deleting wait for your tap. Silence means no.
- Screenshots stay on this PC unless you turn on **Allow screen reading** (during setup, or in Settings > AI and models).
- It does not yet notice a message sent by pressing Send inside every chat app. Watch it in those.

## Local models (optional)

Install [Ollama](https://ollama.com), then set `OLLAMA_MODEL=<name>` and `LLM_PROVIDERS=ollama` in `.env`. Start it
with a large context: `OLLAMA_CONTEXT_LENGTH=32768 ollama serve`. Reading the screen with a local model needs a strong
GPU: on a 4 GB card a 0.8B model pointed at the wrong places and a 4B model did not answer within 5 minutes.

## Network and security

The desktop app listens on this PC only (127.0.0.1) until you tick **Let my Android phone connect** (setup, or You >
Desktop app). It then listens on all network interfaces, and with no `APP_TOKEN` anyone on the same network can use it,
so leave it off on shared networks. (`python -m app.main` run by hand still listens on all interfaces unless `HOST` says
otherwise.)
Never expose port 8080 to the internet without `APP_ENV=production` and a token.

## Android

Build with `cd android && gradlew assembleDebug` and install the APK. Tick **Let my Android phone connect**, then pair from
the QR in Settings > Desktop and devices. Same Wi-Fi, no VPN. Phone control needs the accessibility permission, which is always your choice.

## Troubleshooting

| Problem | Fix |
|---|---|
| Port 8080 busy | set `PORT` in `.env`, or close the other copy |
| Phone shows offline | tick **Let my Android phone connect**; same Wi-Fi, no VPN, app open; scan the QR again |
| Old web app after an upgrade | run `install.ps1` again (it rebuilds) |
| "No language model is connected" | add a key in Settings > AI and models, or set up a local model |
| Voice daemon says another one owns the microphone | close the other daemon window |
| Uninstall says Slipstream is running | tray icon > **Quit Slipstream**, then try again |
| The app shows "could not start" | the message names the log; run the installer again to repair |
| Port taken by another program | the app picks the next free port by itself; scan the phone QR again |

If the backend crashes or freezes, the desktop app restarts it up to three times, waiting longer each time.
Logs: `slipstream.log`, `slipstream_app.err.log` and `app.log` in the data folder.
