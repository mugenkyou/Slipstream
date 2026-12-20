@echo off
title Slipstream launcher
rem Starts everything locally: LiveKit OSS server, backend (API + MCP tools), live voice agent, Slipstream bar.
cd /d "%~dp0"

echo [1/5] LiveKit server (self-hosted, dev keys)...
start "LiveKit" cmd /k "tools\livekit\livekit-server.exe --dev --bind 0.0.0.0"

echo [2/5] Slipstream backend on http://localhost:8080 ...
start "Slipstream backend" cmd /k "cd backend && .venv\Scripts\python -m app.main"
timeout /t 6 /nobreak >nul

if not exist web\dist\index.html (
  echo     building the web app once...
  pushd web && call npm install --no-audit --no-fund && call npm run build && popd
)

pushd backend && .venv\Scripts\python -m app.authkey & popd

echo [4/5] Live voice agent...
start "Slipstream voice" cmd /k "cd backend && .venv-voice\Scripts\python voice_agent.py dev"

echo [5/5] Slipstream bar (desktop overlay)...
start "Slipstream bar" cmd /c "desktop\.venv\Scripts\python desktop\the_slipstream.py"

echo.
echo Slipstream is starting. The web app opens signed in.  Ctrl+Space anywhere to talk. Double-click the bar to open the full app.
