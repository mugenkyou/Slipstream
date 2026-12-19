# Slipstream on Windows: install, run, fix, remove

## Requirements

Windows 10 or 11, Python 3.11 or newer, Git. Node.js 20+ builds the web app. A microphone is needed only for voice.

## Install, upgrade, uninstall

```bat
powershell -ExecutionPolicy Bypass -File install.ps1            :: add -Voice for hands-free voice
git pull && powershell -ExecutionPolicy Bypass -File install.ps1 :: upgrade (quit Slipstream first)
powershell -ExecutionPolicy Bypass -File uninstall.ps1          :: keeps .env, memory and data
```

`-NoShortcut` and `-NoStart` skip the Desktop shortcut and the launch. `uninstall.ps1 -RemoveData` also deletes your
keys, memory and voiceprint, after you type `DELETE`. To back up, copy `.env` and `backend\data`.

## Voice

Run `desktop\voice\.venv\Scripts\python desktop\voice\daemon.py` while Slipstream is running.

| Want | Do |
|---|---|
| Speak a request | "Hey Slipstream, ..." |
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

- **Stop:** the Stop button (web app, bar, phone notification), "Hey Slipstream, stop", pressing Esc twice, or moving
  the mouse while it is about to click.
- Sending, buying and deleting wait for your tap. Silence means no.
- Screenshots stay on this PC unless you set `VISION_CLOUD=1`.
- It does not yet notice a message sent by pressing Send inside every chat app. Watch it in those.

## Local models (optional)

Install [Ollama](https://ollama.com), then set `OLLAMA_MODEL=<name>` and `LLM_PROVIDERS=ollama` in `.env`. Start it
with a large context: `OLLAMA_CONTEXT_LENGTH=32768 ollama serve`. Reading the screen with a local model needs a strong
GPU: on a 4 GB card a 0.8B model pointed at the wrong places and a 4B model did not answer within 5 minutes.

## Network and security

The server listens on all network interfaces so your phone can reach it, and with no `APP_TOKEN` anyone on the same
network can use it. On a shared network set `HOST=127.0.0.1` (no phone) or set `APP_TOKEN` to a long random value.
Never expose port 8080 to the internet without `APP_ENV=production` and a token.

## Android

Build with `cd android && gradlew assembleDebug`, install the APK, and pair from the QR on the PC's home page. Same
Wi-Fi, no VPN. Phone control needs the accessibility permission, which is always your choice.

## Troubleshooting

| Problem | Fix |
|---|---|
| Port 8080 busy | set `PORT` in `.env`, or close the other copy |
| Phone shows offline | same Wi-Fi, no VPN, app open; scan the QR again |
| Old web app after an upgrade | run `install.ps1` again (it rebuilds) |
| "No language model is connected" | add a key in You > API keys, or set up a local model |
| Voice daemon says another one owns the microphone | close the other daemon window |
| Uninstall says Slipstream is running | close the bar, then end Slipstream's `pythonw` (the watchdog) and `python` in Task Manager |

If the backend crashes, the desktop launcher restarts it up to three times, waiting longer each time.
