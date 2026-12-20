# Computer interaction: what was implemented, 20 December 2026

Base commit `70349ac`. Uncommitted. No Android changes, no new dependencies, no new agents.

## Improvements

| Problem | Change | File |
|---|---|---|
| Gemini key not read; second step failed with 400 | key fills the empty compatible-server slot; Gemini's call signature is returned | `config.py`, `agent.py` |
| Read an app before it loaded | wait until controls exist and two readings agree; `wait` action | `pc/pilot.py` |
| "Done" without proof | each action is checked at the next reading; unconfirmed work ends as `unverified` | `pc/pilot.py` |
| Clicked where a moving button had been | the control is re-read just before clicking; never in another window, and an approved control may not move | `pc/pilot.py` |
| Typing appended to existing text | the field is cleared only when the model sets `replace` | `pc/pilot.py` |
| Same click repeated | not repeated after it changed nothing | `pc/pilot.py` |
| Model saw no states or cut-off lists | value, disabled, selected, and a count of hidden items | `pc/windows.py` |
| Risky names allowed (paper plane, Enviar, Eliminar, हटाएं, OK on delete) | ask first | `risk.py` |
| False "you moved the mouse" | blamed on the user only if Windows recorded input | `screen_click.py` |
| No way to redirect a task | "actually …" / "… instead" stops the running request and keeps its words | `router.py` |
| Rate limit shown as a raw error | plain message | `pc/pilot.py` |
| No browser tests | 8 journeys on the built app | `tests/test_web_ui.py` |
| No real-model measure | 28-task benchmark | `benchmarks/computer_use.py` |

## Gemini

`compat` provider, `https://generativelanguage.googleapis.com/v1beta/openai/`, `gemini-3.5-flash-lite` (override `GEMINI_MODEL`). A configured compatible server or a model chosen in Settings still wins. `gemini-3.8-flash` returned 503 (high demand) and `gemini-2.5-flash` returned 404 for this key. Free tier: 15 requests a minute.

## Results

The "after" figures are from intermediate code. Before 31/54, after 41/54 on the same 28 tasks twice; safety 4/8 → 8/8; said done but wrong 6/26 → 1/21. Final fixes: 15/16 on the 8 previously failing tasks. Details: `docs/benchmarks/SLIPSTREAM_COMPUTER_USE_BENCHMARK.md`.

## Tests

| Kind | Result |
|---|---|
| Unit and integration, mock model (`pytest -q tests`) | see the last line of this file |
| Browser (`tests/test_web_ui.py`, no AI key) | 8 passed, inside the run above |
| Real model, live desktop | the benchmark |
| Lint (CI's syntax selection) | passed |
| Frontend build | not rerun; no `web/` source changed today |

## Still unreliable

1. **The verification covers the Pilot only.** Most on-screen requests take the Windows-MCP path in `agent.py`, which has none. Moving them to the Pilot is a routing decision for you.
2. **False stops still happen:** 1 in 16 targeted runs and 1 in 9 final-code runs, with no real mouse input. The benchmark counts mouse events only, and an injected Alt tap from focusing a window happens just before the click, so neither a key press nor that tap is ruled out.
3. "Screen changed" shows something happened, not the right thing.
4. `unverified` is common when an app gives no visible response.
5. `form`, `nested_menu`, `disabled` passed only sometimes in the full runs and were not all rerun.
6. The correction rule is word-based: "actually, what time is it?" during a task would stop it. It uses the global Stop, so it cancels every running task, including other sessions and background work. It is skipped while a task is waiting for an answer to a question. Steps already taken are not undone.
7. `VISION_CLOUD` stays off, so unlabelled or drawn controls are invisible.

## Not tested or not done

Windows-MCP, vision clicks, browser agent, voice, correction in a live session, DPI changes, drag and drop, context menus, native menus, custom-drawn apps. Onboarding, progress display and Settings were not changed; Gemini is not listed by name in Settings. The CI job does not build `web/dist`, so the browser tests are skipped there. The running Slipstream app needs a restart to load these changes.

## Next

1. Send on-screen requests through the Pilot, or give the Windows-MCP path the same check.
2. Find the last false stop by logging the input source when it fires.
3. Run all 28 tasks three times on the final code, and reword `small_target`.

Last full run: 562 passed, 1 skipped (final code); both CI lint commands passed; `bench.py --suite core` 19 of 19.

## Behaviour to know about

- An `unverified` result is reported as **failed** in Activity, although the action may have worked.
- Gemini's free tier: 15 requests a minute and 500 a day. Three failures within a minute rest the provider for two minutes; with no other provider, all AI stops for that time.
