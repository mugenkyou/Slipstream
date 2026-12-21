# Computer interaction

## Execution map

Paths are relative to `backend/app`. The Windows client, voice and Talk share the task endpoint. The planner can request an action. Its description alone is insufficient evidence to report that action as complete.

| Stage | Entry and output | Policy, failure and coverage |
|---|---|---|
| Understand | `main._run_task` → `router.handle` opens a turn, binds task context and tries instant, app launch, layout and chain rules. | A deterministic match needs no model. Device selection precedes tool selection. See test_instant, test_lifecycle and test_mixed_request. |
| Plan | `agent.run` consumes the request and tool schemas. `mcp_tools.drive_pc_app` creates a Pilot PlanStep via `supervisor.submit`. The router returns that task for polling. | Six agent steps, 12 calls, normally 25 seconds per tool. Only read-only transient errors retry after 0.4 and 0.8 seconds. Timeout on a write leaves the effect unknown. The Pilot role has no automatic retry or restart replay. |
| Select | Prefer `desktop_cmd.arrange` and `windows_layout.window_action` for layout, `app_launch._calculator_type` for arithmetic, `instant._named_control` for literal clicks and Pilot for in-app plans. | Desktop model tool list omits overlapping click, edit and shortcut calls when Pilot is available. MCP remains available for specialized operations. DOM work in `agents/browser_agent.run` uses a separate browser and its own gates. |
| Observe | `pc.windows.read` on a COM worker resolves an enabled modal popup and builds a Snapshot. `pc.pilot._steady` samples every 250 ms until two signatures match with controls present. | Default settle budget 4 s, individual Pilot reads bounded at 5 s. A hung COM call may continue on the worker after the await times out. Calculator requires a readable cleared display before input. |
| Ground | `pilot._describe` presents numbered visible controls. `pc.evidence.contextual_match` checks repeated labels against preceding text. `locate` compares type, name and available automation ID. | Duplicates need a unique context clue. A partial tree blocks Pilot control input. Exact-name conflicts ask for clarification. No numeric score is calibrated. See test_windows_evidence. |
| Authorize | `pilot.judge`, `mcp_hub._gate` and `screen_click._judge` use `risk.authorize` and `approvals.request`. | Credential refusals, explicit approval for risky actions and no dispatch on rejection or expiry. The deadline is configured by approval_timeout_s. The desktop input lock is acquired again for validation. See test_risk and test_redteam. |
| Execute | `control.adrive` carries the epoch onto the worker. `pilot._perform` uses UIA or physical input, `win_input` sends stamped UTF-16 key batches. | Recheck target under ownership, check exact root HWND and hit before pointer down. A focus change aborts guarded typing. Input that may already have reached the app is not replayed on error. |
| Verify | `pilot.verify` and MCP use `pc.evidence.effect`. Native window code checks handles and geometry. `instant._screen_pick` treats a visual click as unconfirmed. | Selection, exact field delta, newly predicted label/value, focus, scroll movement, modal return and Calculator display are distinct evidence types. A changed region alone is weak evidence. See test_outcomes, test_pilot and test_input_owner. |
| Recover | Stale snapshots trigger a fresh look and a new plan. A premature done gets a second reading. Repeated uncertain clicks, edits, opens and keys are suppressed. | Default 12 looks, 25 actions, 120 s per Pilot budget. Only user approval extends it. A failed edit blocks subsequent submission. No automatic destructive recovery. |
| Report | Pilot returns status, summary, history and action records. `agents/pilot_agent`, `supervisor._synthesize`, `timeline.outcome` and `brands.activity` propagate evidence to the app and overlay. | Pilot's legacy unverified maps to unconfirmed. Terminal task status describes job lifecycle. Read result.outcome for the action verdict. The task list exposes outcome directly. No new database or service. |

## Observation and evidence

A snapshot stores the window handle and title, observation time, owner for a resolved popup, up to 500 retained UIA elements, a partial flag and a 150-element presentation. UIA builds its cache before the Python collection limit. It may still be expensive. Goal words with fewer matches and focused controls receive priority. Matching checks the larger inventory. Labels are limited to 120 characters and readable values to 20,000 (verification compares the whole text), with 80 shown to the planner. Password values are excluded. Offscreen controls and unrealized virtual items require another view. The model sees a bounded history, not the full inventory.

For a physical click, UIA bounds are screen pixels. The hit must belong to the exact root, except that menu items and dropdown items may sit in a popup of the same app (the element at the point must still match; a dialog locks its owner and never passes). The Pilot can click, right-click and double-click.

A target refused before any input (covered, changed, window not brought forward or unreadable) raises `NotSent`: the Pilot looks again and replans, gives up after three, and never accepts `done` while the last input was refused. When the app's own non-activating popup (autofill, suggestions) covers a text field, the field is focused through UI Automation without a click.

The hit rule For visual input, image scaling and the signed origin are applied before checking a small live patch against the original capture. A risky visual target must also retain the same name and remain within eight pixels on the approval reread. Pixel drift can cause a conservative refusal. The model does not get a new screenshot for ordinary UIA actions.

Action records distinguish send status, action, grounded index/type and point when applicable, dispatch method, approval, before/after handles, timings, observed effect or failure. They deliberately omit typed content. A dispatch can remain unconfirmed even if a fixture later proves success. An observed effect does not independently certify a complete natural-language objective. Pilot still uses the model for final interpretation. In particular, confirmation of a later navigation step is not a proof of every earlier step. Browser DOM actions, native window replies and vision do not expose every Pilot record field.

Windows-MCP remains a separate process. Its own snapshot supplies labels. The fast agent prompt marks truncation at 9,000 characters. Live UIA corroborates supported input before dispatch and reads again after 500 ms. Missing or incompatible metadata can block legitimate targets. Batch MultiEdit and MultiSelect cannot revalidate between actions and are refused. A transport timeout cannot recall already sent input. External tools outside the desktop paths retain their own semantics.

## Stop and correction

- `control.stop(reason)` cancels running work and blocks further input; the reason appears in the result.
- A message such as "actually, …" or "… instead" sent while a request is running stops it and carries its words into the new one (`router.correct`). Steps already taken are not undone.

## Models

`compat` is any OpenAI-compatible server. A Google key (`GEMINI_API_KEY`) fills it when no other server is set; default `gemini-3.5-flash-lite`, override with `GEMINI_MODEL`. Gemini's per-call signature is returned on later turns (`agent._signature`). `GET /health` shows which providers are configured.

## Diagnostics

Typing goes 16 characters at a time, except into Notepad and WinUI/Store windows, which read late and get one character per 30 ms (`win_input._pace`). Identical controls listed twice count once.

WinUI pop-up menu items, and WinUI buttons that hit testing places under the app's text area, are invoked by name through UI Automation. A title losing its leading `*` confirms a save.

`backend/eval/pc_menus.py` checks menus, double-click, Stop, a covered window and window commands on the live desktop without a model. `benchmarks/computer_use.py` records each run's model calls, actions, history with verification notes, stop reason and whether a real mouse was touched. See `docs/benchmarks/`.
