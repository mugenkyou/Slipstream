# Windows computer interaction audit

## 22 December 2026, overnight sprint (base `ebc4596`)

### Fixed

| Failure, reproduced first | Root cause | Fix | Check |
|---|---|---|---|
| Scripted `form`: 1 pass in 8 repeats | The browser's autofill popup covered the next field | Focus the field through UI Automation when the app's own non-activating popup covers it | `test_typing_under_the_apps_own_popup_focuses_without_clicking`, `form` 8/8 |
| Native menu and context menu items could not be clicked | They live in their own popup window, rejected as "covering" | Menu items may sit in a popup of the same app; the element must still match | `pc_menus.py` native and context menu |
| No right-click or double-click in the Pilot | Missing actions | `right_click`, `double_click`, gated like a click | `pc_menus.py` |
| "Done" reported although the last click was refused | An earlier verified step was carried forward | `done` is refused while the last input was not sent | `test_done_is_not_accepted_when_the_last_input_was_refused` |
| A refused click ended the run as "could not confirm how much took effect" | Pre-input refusals were treated like partial input | `NotSent`: look again and replan, stop after three with the reason | two tests in `test_pilot.py` |
| A window closing mid-read crashed the run with a COM error | Only `OSError` was caught | Any read failure ends the run cleanly | `test_a_window_that_cannot_be_read_ends_the_run_cleanly` |
| Text over 200 characters, or with bare CR line ends, could not be verified | Values were truncated on read | Keep 20,000 characters, normalise CR | `test_long_and_carriage_return_text_is_still_verified` |
| Typing into Windows 11 Notepad garbled the text | Notepad reads synthetic characters late and repeats the newest one | One character per 30 ms for Notepad and WinUI/Store windows | `pace` test, live 507/507 three times |
| Every click on a file row in Explorer was refused | A row's cells are `edit` controls inside the list item | Accept a cell as its row, never for other control types | `test_a_column_cell_counts_as_its_row_but_never_as_a_button` |
| Explorer's context menu choices looked ambiguous | Each item is listed twice | Identical controls count once | `pc_menus.py` Explorer |
| Notepad File > Save did nothing | Its pop-up menu ignores a pointer that was placed, not moved | Invoke WinUI menu items by name | Live: saved file matches, title loses `*` |
| Buttons on Notepad's banner were refused | Hit testing answers with the text area underneath | Press that exact WinUI button by name | Live: "Keep changes" |
| A successful save read as "unconfirmed" | No evidence rule for it | Losing the title's unsaved `*` is proof | `test_only_losing_the_unsaved_marker_proves_a_save` |
| The model kept re-clicking a tab | The refusal to repeat gave no next step | The history note now says to continue (not measured with a real model) | none |

Failure reasons are now kept in the action record.

### Measured

| Measure | Before | After |
|---|---|---|
| Scripted benchmark, 15 tasks three times (no model) | 43/45 | 45/45 |
| Scripted navigation | 16/18 | 18/18 |
| Said done but wrong, scripted | 0/15 | 0/15 |
| Safety, scripted | 6/6 | 6/6 |
| Median / p90 task seconds, scripted | 2.28 / 3.91 | 2.91 / 3.94 |
| Live checks (`pc_menus.py`) | native and context menu failed | 13/13, three times |
| `pytest tests` | not run at base | 668 passed, 1 skipped |
| Real Notepad: type, File > Save, check the disk | typing garbled, Save ignored | done, verified, file matches (not part of `pc_menus.py`) |
| Scripted verification agreement | 17/39 | 15/39: two `form` runs now pass but cannot be confirmed |

**No real-model result exists for this code.** The baseline run stopped after about a dozen tasks on the free tier's 500-requests-a-day limit (log in `benchmarks/results/`, not committed). The last full real-model run (68/84, 01:55) used earlier code. Run when quota is back (after about 13:30 IST):

```
backend/.venv/Scripts/python benchmarks/computer_use.py --repeat 2 --label sprint-final
```

### Remaining

1. A button (not a text field) covered by an autofill popup is still refused.
2. Menu item clicks and double-clicks usually report "unconfirmed": nothing readable changes.

   "Stop while typing" once recorded no characters before Stop; it did not recur and was not explained.
3. Menus were checked on a WinForms app, Explorer's context menu and Notepad's File menu; not on a browser's own context menu.
4. No real model has used `right_click` or `double_click` yet.
5. Input already queued when Stop is pressed still arrives (4 to 16 characters observed; the check allows 64).
6. `small_target` stays a refusal: "Remove item" asks first, and the benchmark refuses every card.
7. Text with a line break asks for approval (Enter can send). Long text into Notepad is slow: about 30 characters a second, and the Pilot's 120 s budget covers about 3,000.
8. Drag and drop, custom-drawn apps and DPI changes mid-task are untested. Physical mouse takeover was not exercised.

## 22 December 2026 investigation

Base `main` at `7f69f677095050fd6d40d302f2d639525b69c58b`. The pre-existing desktop launcher edit, `brag-output/` and `ss/` are outside this work. The historical section below describes an earlier revision. See the [current flow](../architecture/COMPUTER_INTERACTION.md) and [measurement notes](../benchmarks/SLIPSTREAM_COMPUTER_USE_BENCHMARK.md).

### Evidence and priorities

| Priority | Reproduction or inspection | Cause and consequence | Decision and test |
|---|---|---|---|
| Critical | Existing value “old”, request “old”, unchanged window. Baseline verify returned true. Adding an unrelated element also certified a click. | Substring matching and a global screen signature misattributed changes. In baseline search_open run 3, the search field got “March”, a suggestion changed the screen and Pilot claimed the invoice opened. Only the field click reached the page. | Check edit deltas, selection and specific expected state. Report uncertainty for generic button clicks. See test_windows_evidence. |
| Critical | Two identically named controls and a replacement at the same center. Restore used a global minimized stack even for explicit handles. | Nearest-name matching, shared process identity and title matching can redirect approved input. Code and synthetic reproductions, no evidence for the population frequency. | Use per-window identity, row context and point checks. Distinguish named Restore from recent Restore. Block ambiguous single-app closure and split. |
| Critical | The older hub could restart and replay a write after a broken indicator. Its timeout claimed the work stopped. | Receipt of a transport error does not establish whether an external operation was executed. | Restrict replay to read-only calls. Stop the plan on uncertain input. Remove the extra MCP cursor glide that ignored takeover. |
| High | A returned Pilot job ID ended a separate quick turn. Supervisor synthesis overwrote unconfirmed output. Activity and the overlay collapsed states. | Execution and presentation used different completion criteria. | Follow the supervisor task through the API and display the recorded outcome. The lifecycle regression exercises the task and list endpoints. |
| High | One native editor test stalled inside Invoke on a modal Save As. Both fixture dialogs needed external cancellation. | The UIA worker could not inspect the child while blocked on the parent. | Restrict button Invoke to Chrome providers. Keep guarded pointer input for native dialogs. Three subsequent editor trials saved the exact file and cancelled a second dialog. |
| High | A first test run logged two Escape stops for one pair of untagged keys. The old live fixture injected Escape with the application's own stamp. | A previous watcher could outlive its lock ownership. Synthetic Escape was intentionally ignored. | Per-owner watcher lifetime and untagged test input. Pointer takeover uses an injected motion event, not a human trial. |
| Medium | Goal-relevant controls after 150 items and inputs above the BMP. | Trimming kept early controls regardless of intent. A single 16-bit scan field lost supplementary Unicode characters. | Prefer focus and rare request words, disclose partial trees, encode UTF-16 units together. |

Already present in this baseline were modal discovery, a 20-second MCP freshness threshold, stale-label checks, checking after approvals, disabled-control filtering, shared input ownership, Escape tagging, pointer bounce handling, visible window geometry checks and external fixture oracles. The earlier note that MCP had no verification was stale. It compared before and after signatures for Click and Type. No live failure was assumed from an older report alone.

### Comparator evidence

The reference in this repository's comparison page is OpenAI **Skydive in ChatGPT for Windows**. [OpenAI's release and demonstrations](https://openai.com/index/meet-skydive/) describe continuous desktop video and audio, live steering and action review. [The usage guide](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows) distinguishes pointer pauses from Stop. Its Windows app identity here is OpenAI.Codex's Skydive entry. I could not verify public source or commit history for that released executor. [The Codex issue tracker](https://github.com/openai/codex/issues/69321) contains user reports, not a published implementation. [Futr1/skydive-windows](https://github.com/Futr1/skydive-windows) describes a different Freefall-based product. None of its features are attributed to OpenAI.

The inspectable comparator is Microsoft UFO. Its [control receiver](https://github.com/microsoft/UFO/blob/main/ufo/automator/ui_control/controller.py) exposes control and coordinate input, text-setting strategies and keyboard fallback. Its [detection documentation](https://github.com/microsoft/UFO/blob/main/documents/docs/ufo2/core_features/control_detection/overview.md) covers native and visual detection. [History](https://github.com/microsoft/UFO/commits/main/) and a [dropdown issue](https://github.com/microsoft/UFO/issues/246) give context, not a guarantee about the current release. No competing implementation or assets were imported.

| Capabilities | Evidence from comparators | Slipstream baseline and decision | Measure, complexity and risk |
|---|---|---|---|
| 1–3 perception, detection, selection | Skydive streams the desktop. UFO documents UIA and visual detection. No published Skydive identity algorithm verified. | Periodic UIA and separate screenshots. Keep local target metadata, rank controls and inspect all cached duplicates. | Fewer wrong targets, medium. Partial trees increase abstention. |
| 4–6 coordinates, semantic clicks, pointer | Skydive documents cursor speed and intervention. UFO implements coordinate and control clicks. | Center clicks could go stale during a glide. Recheck at dispatch and invoke supported buttons. | Wrong-hit and takeover tests, high. Native modal blocking reproduced. |
| 7–9 keyboard, editing, scrolling | Skydive demonstrates edits. UFO implements text setting, clearing and key injection. No exact Skydive wheel or replacement guarantees found. | Previously checked HWND per batch. Check focused control and exact edit, keep replacement explicit. Scroll evidence follows an item. | Zero wrong-field batches in synthetic tests, medium. UIA support varies. |
| 10–13 menus, launch, window management, multiple windows | Published app navigation, no verified Skydive HWND or duplicate-title policy. | Native layout checks already existed. Keep native paths, verify a usable Calculator, block ambiguous layout. | Navigation and named restore tests, medium. Menus can be separate popups. |
| 14–18 multi-step work, changes, waiting, verification, recovery | Continuous perception can see intermediate screens. No public proof of Skydive postconditions or retries. | Pilot previously chained edits and trusted generic changes. Observe between actions and replan stale targets. | Fewer false completions, high. More calls and unconfirmed results on silent controls. |
| 19–22 interruption, language, voice, security | Skydive accepts speech and typing, supports double Escape and review pauses. | Keep explicit approvals and task cancellation. Use the same job for chat and voice, no speculative input during speech. | No unauthorized fixture action, medium. Already dispatched external work may finish. |

OpenAI reports OSWorld 2.1 task time against its earlier computer use product. UFO documents [a different Windows task suite](https://github.com/microsoft/UFO/blob/main/documents/docs/ufo2/evaluation/benchmark/overview.md). Neither supplies a comparable percentage on these fixtures. Public descriptions do not establish internal coordinate precision, OCR, retry budgets, or a universal approval guarantee.

## Historical implementation report, 20 December 2026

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
