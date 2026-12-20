# Computer interaction

What the code does today. Not a plan.

## Control paths

| Path | Entry | Sees the screen by | Checks the effect |
|---|---|---|---|
| Instant rules | `router.py` → `instant.try_handle` | window titles | some commands only |
| Agent + Windows-MCP `pc_*` | `agent.run` | Windows-MCP snapshot (9,000 characters) | **no** |
| Pilot | `agents/pilot_agent.py` → `pc/pilot.py` | UI Automation (`pc/windows.py`) | **yes, see below** |
| Vision click | `instant._screen_pick` → `screen_click.py` | screenshot (off unless `VISION_CLOUD=1` or a local vision model) | no |
| Browser agent | `agents/browser_agent.py` | page DOM, separate browser | no |

The verification below applies to the **Pilot path only**. Most on-screen requests still go to the Windows-MCP path, which has none of it.

## The Pilot loop

1. **Wait for the app** (`pilot._steady`): read until there is something beyond the title bar and two readings match, at most 5 × `pilot_settle_s`. Stop ends the wait.
2. **Observe** (`windows.read`): up to 500 nodes walked, 150 kept. Plain text is dropped first; screen order is preserved. Each control carries value, enabled and selected state. Password values are never read.
3. **Plan**: the model gets the numbered list, marks for disabled and selected, and "N more items are not listed".
4. **Judge** (`risk.py`): sends, deletes, payments, unnamed controls and unrecognised fields need the user's Yes. "OK" or "Continue" take their dialog title's risk.
5. **Act**: a disabled control is not clicked.
6. **Verify** (`pilot.verify`) at the next reading:
   - typing: the field's value must contain the text; if the value cannot be read, the screen must have changed
   - everything else: title, controls, positions, values or states must differ. Focus is ignored.
7. **Finish**: "done" is accepted only if the last action was confirmed. Otherwise the model is told once; a second "done" ends as `unverified` with a plain message.
8. **No blind repeat**: a click that changed nothing is not issued again on the same control.

`wait` lets the model pause 1.5 s for a loading app. Limits on looks, actions and seconds are unchanged.

## What verification does not do

"The screen changed" proves something happened, not that it was the intended thing. Task-level success is only independently checked by the benchmark.

## Stop and correction

- `control.stop(reason)` cancels running work and blocks further input; the reason appears in the result.
- A message such as "actually, …" or "… instead" sent while a request is running stops it and carries its words into the new one (`router.correct`). Steps already taken are not undone.

## Models

`compat` is any OpenAI-compatible server. A Google key (`GEMINI_API_KEY`) fills it when no other server is set; default `gemini-3.5-flash-lite`, override with `GEMINI_MODEL`. Gemini's per-call signature is returned on later turns (`agent._signature`). `GET /health` shows which providers are configured.

## Diagnostics

`benchmarks/computer_use.py` records each run's model calls, actions, history with verification notes, stop reason and whether a real mouse was touched. See `docs/benchmarks/`.
