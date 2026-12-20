# Contributing

## Set up

Windows 10/11, Python 3.11+, Node.js 20+, Git.

```bat
git clone https://github.com/mugenkyou/Slipstream
cd Slipstream\backend
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
copy ..\.env.example ..\.env
.venv\Scripts\python -m app.main
```
In a second terminal: `cd web && npm ci && npm run build`.

## How it is laid out

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) maps the modules. [AGENTS.md](AGENTS.md) has the longer notes.

## Checks to run

```bat
cd backend
.venv\Scripts\python -m pytest -q tests
pip install ruff==0.17.*
ruff check --isolated --select E9,F63,F7,F82 app tests eval
cd ..\web && npm ci && npm run build
```
The browser tests need `web/dist` and `playwright install chromium`.

`benchmarks/computer_use.py` uses a real model and moves your mouse. Run it only on purpose; it is not part of CI.

## Adding a feature

1. Open an issue first for anything large.
2. Keep the change small and use what the codebase already has.
3. A new tool needs a risk class in `backend/app/risk.py`; an unknown tool is treated as destructive.
4. Anything that sends, pays or deletes must go through approval, enforced in code.
5. Report success only when the result was checked; otherwise report it as unconfirmed.
6. Add a test, and update the docs that describe the behaviour.

## Bugs and pull requests

Use the issue templates. Never paste keys, tokens or screenshots showing private information. Report security problems
as described in [SECURITY.md](SECURITY.md), not in a public issue.

By contributing you agree your work is released under the [MIT licence](LICENSE).
