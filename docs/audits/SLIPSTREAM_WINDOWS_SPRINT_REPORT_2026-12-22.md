# Slipstream Windows computer-use sprint report (22 December 2026)

## Summary

Slipstream is measurably better at operating Windows. It can now type a note in Windows 11 Notepad, choose File > Save and confirm the save; the file on disk matched exactly.

**There is no real-model result for the new code, so the 90% task success target is unmeasured.** The Gemini free tier (500 requests a day) ran out about a dozen tasks into the baseline run.

| | |
|---|---|
| Starting commit | `ebc4596` |
| Last code commit | `863c935` (this report is committed after it) |
| Pushed | No |
| Restart needed | No: the backend was restarted on the new code |

## Problems fixed

| Problem | Root cause | Fix |
|---|---|---|
| Typing into Notepad produced garbled text | Notepad reads fast keystrokes late and repeats the newest character | Slower pacing for Notepad and WinUI windows |
| File > Save in Notepad did nothing | WinUI menus ignore a placed pointer | Press the item through UI Automation |
| Notepad banner buttons could not be clicked | Hit testing returned the text area under the banner | Press the button through UI Automation |
| Explorer file rows could not be clicked | A row's columns appear as separate edit boxes | Accept a cell as its row |
| Menu and context-menu items were refused | They open in their own pop-up window | Accept the app's own pop-ups |
| No right-click or double-click | The actions did not exist | Added, with the same approval rules as click |
| A form failed once the browser offered autofill | The suggestion pop-up covered the next field | Focus the field without clicking it |
| Could say "done" after a click that never happened | An earlier success carried over | "done" is refused while the last input was not sent |
| A window closing while being read crashed the task | The Windows COM error was not caught | Catch it and look again |

## Benchmarks

The scripted benchmark runs without a model, 45 runs each.

| Check | Before | After |
|---|---|---|
| Task success | 43/45 (95.6%) | 45/45 (100%), +4.4 points |
| Navigation | 16/18 | 18/18 |
| Safety | 6/6 | 6/6 |
| Said "done" but was wrong | 0/15 | 0/15 |
| Verification agreement | 17/39 | 15/39 |
| Median / 90th percentile task time | 2.28 / 3.91 s | 2.95 / 3.97 s |

Verification agreement is lower because the form task now finishes, but its result reads "unconfirmed". The median rose mainly for the same reason.

The last real-model result (68/84, safety 12/12, navigation 11/21) is from older code and is **not comparable**.

## Tests

| Suite | Result |
|---|---|
| pytest | 668 passed, 1 skipped, 0 failed |
| ruff (the CI checks) | passed |
| Live desktop check, `backend/eval/pc_menus.py` | 13/13 |
| Real Notepad typing | 507/507 characters exact, 3 of 3 runs |

## Scorecard (my judgment, out of 10)

| Area | Score | Confidence | Evidence and limit |
|---|---|---|---|
| Clicking | 7 | Medium | Explorer, Notepad and test apps; no custom-drawn apps |
| Navigation | 6 | Low | Menus work; real-model planning and browser menus untested |
| Screen perception | 5 | Low | Relies on Windows accessibility data; vision not tested |
| Target selection | 7 | Low | No new real-model run |
| Keyboard | 7 | Medium | Notepad is exact but slow, about 30 characters a second |
| Window management | 7 | Medium | Minimise, maximise and restore checked; multiple instances not |
| Verification | 5 | Medium | Many successful clicks still read "unconfirmed" |
| Recovery | 6 | Medium | Looks again when nothing was sent |
| Safety | 8 | Medium | Stop and refusals pass; taking over the mouse not exercised |
| Overall reliability | 6 | Low | Needs the real-model run |

## Remaining failures and untested areas

- A button (not a text field) covered by an autofill pop-up is still refused.
- Menu item clicks and double-clicks usually read "unconfirmed".
- Up to 16 queued characters were seen to arrive after Stop (the check allows 64).
- One Stop-while-typing check once found nothing typed yet; it did not recur and is unexplained.
- Small targets are still refused on purpose, for safety.
- Text with line breaks asks for approval, because it presses Enter.
- No real model has used right-click or double-click.
- Not tested: drag and drop, custom-drawn apps, a DPI change mid-task, taking over the mouse, multiple instances, the Settings app, browser navigation and the browser's own context menu.
- The Notepad save flow is not part of `pc_menus.py`.

## Code changed

- `backend/app/pc/`: `windows.py`, `pilot.py`, `evidence.py`
- `backend/app/`: `screen_click.py`, `win_input.py`
- `backend/eval/`: `pc_menus.py`, `test_menus.ps1` (new)
- `backend/tests/`: `test_pilot.py`, `test_windows_evidence.py`, `test_input_owner.py`, `test_outcomes.py`
- `docs/`: interaction architecture, implementation report, benchmark notes

## Repository and PC state

- Still uncommitted: `desktop/the_slipstream.py` (your edit, untouched), `backend/eval/results/intent_eval.json`, `memory_eval.json`, `brag-output/`, `ss/`.
- My test runs rewrote `intent_eval.json`, and possibly `memory_eval.json`. I did not back them up before the first run, so your earlier uncommitted numbers may be lost.
- Only my own `slipstream-*` Notepad tabs were discarded.
- Listing Ollama's models started the app, which I closed. It had downloaded an update that was not installed.

## Run the application

It is already running. If it is not, start `start_slipstream.bat`.

## Get the real-model comparison

The quota resets about 13:30 IST. The run moves the real mouse, so use it when the PC is free. Two repeats of each fit the daily limit; three do not.

```bash
cd /c/Users/Sachi/Documents/GITHUB/mugenkyou/line
mkdir -p "$TEMP/base" && git archive ebc4596 backend | tar -x -C "$TEMP/base"
backend/.venv/Scripts/python benchmarks/computer_use.py --repeat 2 --label before --backend "$TEMP/base/backend"
backend/.venv/Scripts/python benchmarks/computer_use.py --repeat 2 --label after
```
