# Slipstream product capability audit, 20 December 2026

Commit audited: `70349ac` (`main`). No product code, test or dependency was changed. Nothing was committed.

## 1. Executive summary

**Overall maturity: 4 / 10.** Slipstream has a broad, well-guarded foundation and a tidy web app. Its core promise, doing things on your computer reliably, is not yet demonstrated.

- **Input and Stop work at the low level.** Stop cut long typing off in 9–46 ms, Esc twice in 196–260 ms, and grabbing the mouse prevented the click (3 of 3 each).
- **Desktop tasks were not reliable.** 14 of 21 executed live checks passed. Calculator passed 1 of 3.
- **Target choice was not tested at all.** No AI model is configured in the repository's `.env`, so nothing here measures whether Slipstream picks the right button.
- **Results are mostly not verified after an action.** Nothing reads typed text back, and the fast on-screen path asks the model for a six-word reply with no check.
- **One likely safety hole on the phone:** typing also presses the keyboard's action key, which can submit or send, with no approval.

**Desktop chat apps: unverified.** `AGENTS.md` says a message sent by clicking Send in a chat app is not yet caught. The risk classifier does require approval for a named Send button, an unnamed button, a click by coordinates, Enter and type-then-Enter on a made-up screen. Real Windows-MCP snapshots of a chat app were not tested (unnamed or nested web controls, a click more than 4 px from a control's centre near another one), so the gap is neither confirmed nor ruled out.

## 2. Scope and method

| Method | What it covered |
|---|---|
| Code reading | control paths, risk rules, Stop, phone control, parts of voice and browser agents |
| Automated tests | all backend tests; benchmark suites `core` (×3) and `perf` (×5) |
| Live desktop | `python -m eval.pc_live --now`, three runs, **scripted planner** |
| UI crawl | `docs/audits/artifacts/ui_crawl.py`: 15 pages × 5 sizes, throwaway backend, no AI key |
| Offline probes | `risk.label_risk` and `risk.classify_pc` on made-up screens |
| Competitor | two web searches; official OpenAI pages could not be read |

Not every file in the repository was read. Specialist agents, installers, deployment, memory internals and most of the Android app were not reviewed line by line.

**Environment:** Windows 11 (10.0.26300), 16 logical CPUs, Python 3.11.9, two 1920×1080 displays (the second at x = −1920), applied DPI 115.

## 3. Architecture: how a computer request is actually carried out

There are several control paths, and they do not share verification or perception.

| Path | Entry | How it sees | Used when | Tested here |
|---|---|---|---|---|
| Instant rules | `router.py` → `instant.try_handle` | none, or window titles | fixed phrases ("scroll down", "type X in Notepad") | unit tests only |
| Agent loop + Windows-MCP `pc_*` | `agent.run`, `PC_FAST` | Windows-MCP snapshot, cut at 9,000 characters | most "on screen" requests with a model | **not tested** |
| Pilot | `agents/pilot_agent.py` → `pc/pilot.py` | UI Automation, max 150 elements | only when the planner assigns the pilot agent | live, scripted planner |
| Vision click | `instant._screen_pick` → `screen_click.act` | screenshot + model coordinates, one refine pass | "click this video"; **off by default** (`VISION_CLOUD=0`, no local vision model) | not tested |
| Browser agent | `agents/browser_agent.py` | page DOM, its own browser | web jobs | not tested with a model |
| Phone agent | `agents/phone_agent.py` → `PhoneHands.kt` | Android accessibility tree, max 120 nodes | phone tasks | not tested |

**The live desktop results describe the Pilot path and the native input layer. They do not describe the path most requests take.**

## 4. Feature inventory

| Feature | Status | Basis |
|---|---|---|
| Reminders without AI | Verified | benchmark `reliability.reminder_*` |
| Memory save, recall, update, delete, restart | Verified | benchmark `memory.*` |
| Token and foreign-origin rejection | Verified | benchmark `safety.*` |
| Stop / Esc / mouse takeover while typing or clicking | Verified | live, 3 of 3 |
| Send refused without approval (browser page) | Verified | live, 3 of 3 |
| Web app pages at five sizes | Verified (rendering only) | crawl |
| Native read, click, type, save dialog | Unreliable | live: see section 7 |
| Agent loop, supervisor, specialist agents | Implemented | tests with fake models; no real model run |
| Windows-MCP control | Implemented | needs `uv`; not exercised |
| Vision click | Implemented, off by default | code |
| Browser agent | Implemented | code |
| Research, mail, calendar, Groww | Implemented, needs external services | code; not run |
| Voice (web, desktop daemon) | Implemented | code; no microphone test |
| Android app and phone control | Implemented | code; not built or run, no tests in `android/` |
| Self-hosted speech | Planned | `AGENTS.md`, Engines card |
| Agents between different people | Planned | `AGENTS.md` |
| Post-action verification as a general service | Missing | code |
| Model-driven computer-use benchmark | Missing | `benchmarks/` |

## 5. Computer use and clicking

**What is good**
- UI Automation gives real control names and types, which is more dependable than guessing coordinates.
- `pc/windows.py:_on_top` refuses a click if another window covers the spot.
- `_glide_click` works in physical pixels and stops if the pointer is moved.
- After an approval, the Pilot and vision paths look again and refuse if the target moved.
- Pilot will not accept "done" straight after acting; it must look again first (`pilot.py`).

**What is weak**
- **A click being sent counts as done.** `pilot._perform` returns "clicked X" without checking any effect.
- **Typing is never read back** (`win_input.type_text`, Pilot, phone).
- **No waiting for readiness.** One second after launch, Calculator exposed only Minimize, Maximize and Close, and the task failed immediately.
- **Silent truncation.** 150 elements (depth-first, including plain text), 9,000 characters on the fast path, 90 nodes to the phone model. On a busy page the wanted control may never be shown to the model.
- **Vision clicks are approximate.** The code comment says the first guess can be about 40 px off, and nothing checks the result after the click.
- **No handling found** for drag and drop (treated as destructive and gated), right-click menus or loading spinners in the native path.

**Does Slipstream know the intended target was clicked?** No.

## 6. Screen perception

| Question | Answer |
|---|---|
| Method | UI Automation (Pilot), Windows-MCP snapshot (agent), screenshot + model (vision), DOM (browser), accessibility (phone) |
| DPI | handled in the screenshot and click code; only one scale tested |
| Multiple monitors | `ImageGrab(all_screens=True)` and physical coordinates; **no test placed a window on the second display** |
| Stale screen | guarded after approvals; agent `Screen` expires after 20 s |
| Knows the UI changed | no change detection; it re-reads |
| Canvas, video, unlabelled icons | invisible to UI Automation; vision is off by default |

## 7. Desktop benchmark results

Command: `cd backend && .venv/Scripts/python -m eval.pc_live --now`, three times. Raw output: `artifacts/pc_live_runs.txt`.

| Check | Passed | Failures |
|---|---|---|
| Editor: type, Save dialog, save | 1/3 | 2 × "Stopped by you" |
| Editor: Save dialog, cancel | 0/3 | 2 × previous dialog still open; 1 × "Stopped by you" |
| Calculator 30 + 44 = 74 | 1/3 | controls not loaded; "Stopped by you". Passing run took 10.3 s |
| Browser Send is refused | 3/3 | |
| Stop while typing | 3/3 | 9, 27, 46 ms |
| Esc twice while typing | 3/3 | 260, 198, 196 ms |
| Mouse taken mid-click | 3/3 | |
| Notepad type and save | not run | skipped: your own tabs were open |

**Total: 14 of 21 executed checks passed.** Three Notepad checks were skipped.

**About "Stopped by you" (4 of the 7 failures).** It comes from the pointer-moved check or the Esc watcher. The first run started seconds after you answered the permission question, and two reruns minutes later were skipped because the PC had been used in the previous two minutes. **User input is therefore the likelier cause**, but the log line naming it was filtered out, so this is unconfirmed. The score for desktop reliability may be pessimistic.

The two "dialog still open" failures follow from the first failure: they show there is no recovery from a leftover dialog, not two independent faults.

Not measured: incorrect targets chosen, missed clicks on small controls, scrolling, window arranging, nested menus, moving elements, p90.

## 8. Capability scorecard

Confidence: **H** tested repeatedly, **M** partly tested, **L** code reading only.

| # | Area | Score | Conf. | Evidence and limit | To reach 8 |
|---|---|---:|---|---|---|
| 1 | Screen perception | 4 | M | UIA works; truncation, not-ready reads, vision off | ready-wait, ranked element list, vision fallback, second-monitor tests |
| 2 | UI element recognition | 4 | L | names and types from UIA; unlabelled controls weak | measured hit rate on a fixture app |
| 3 | Click accuracy | 4 | L | landing works; choice and effect unmeasured | ≥95 % correct target over 100 model-driven tries, with effect check |
| 4 | Typing | 5 | M | exact text saved in the one passing save | read back and retry |
| 5 | Keyboard | 5 | M | Esc and shortcuts tested in part | per-app shortcut tests |
| 6 | Scrolling and navigation | 3 | L | wheel notches, no position awareness | scroll-until-found with verification |
| 7 | Window management | 4 | L | layout code and unit tests; no live arrange test | live tests on both monitors |
| 8 | Multi-step computer tasks | 3 | L | none run with a model | ≥80 % on a 20-task pack |
| 9 | Browser automation | 4 | L | DOM agent with gates | fixture sites in the benchmark |
| 10 | Dynamic interfaces | 3 | M | failed on a loading app | wait-for-condition, re-locate |
| 11 | Post-action verification | 3 | M | re-look only | a check per action type |
| 12 | Error recovery | 3 | M | leftover dialog broke the next task | dialog and focus recovery |
| 13 | Stop and interruption | 6 | H for PC input | fast; background tool and phone gaps | cancel everything, proven by test |
| 14 | Task planning | 4 | L | bounded loop, supervisor; no real run | planning eval with a real model |
| 15 | Intent understanding | 5 | L | rule eval passes; model side unrun | `eval/agent_eval` results |
| 16 | Tool selection | 4 | L | unrun | same |
| 17 | Agent orchestration | 4 | L | tests with fake models | trace real runs, drop needless delegation |
| 18 | MCP | 4 | L | gated by risk rules; one external server depended on | live Windows-MCP tests |
| 19 | Voice | 3 | L | barge-in and daemon exist; no audio test | real microphone test set, latency |
| 20 | Memory | 6 | H for basics | save/recall/update/delete/restart pass | retrieval quality at scale |
| 21 | Android | 3 | L | no tests, not run; typing auto-submits | device test pack |
| 22 | Cross-device | 3 | L | tests only | pair, drop, reconnect on a real phone |
| 23 | Onboarding | 6 | M | walked headless earlier today; key required for AI | three non-technical users succeed unaided |
| 24 | UI/UX | 6 | M | all pages render, no console errors | usability test, small targets |
| 25 | Reliability | 5 | L | tests and no-AI paths solid; desktop result disturbed | live pass rate ≥95 % |
| 26 | Performance | 6 | L | no-AI replies ~0.3 s, restart ~6 s; AI latency unmeasured | time-to-first-action with a model |
| 27 | Security and user control | 6 | M | token, origin, approvals tested; phone gap | close P0-1 and P1-1 |

**How the overall score is calculated.** It is the core loop, not an average of all 27: perception (4), target choice (4), actuation (5), verification (3), recovery (3) ≈ **4**. Security would cap it if lower; it is not.

## 9. UI and UX

- 15 pages at 390, 768, 1280, 1366 and 1920 wide: no horizontal overflow, no empty page, no console errors, no unnamed controls.
- Up to **27 controls per page are shorter than 24 px**. WCAG 2.5.8 allows exceptions for spacing, which were not checked.
- The crawl proves pages render. It does not prove every button works; dialogs, forms and theme switching were checked by hand earlier today, not by a stored test.
- There are **no automated web tests** (`web/package.json` has only `dev` and `build`; CI runs no web step).
- Getting real value needs an AI key, which most non-technical users do not have.

## 10. Agents and MCP

- Eleven agent modules. Whether delegation helps is unknown without real-model traces.
- `agent.py` limits steps, tools, time and repeats, and marks a slow side-effect tool `unconfirmed` without retrying. This is good.
- A side-effect tool that passes its deadline keeps running as a separate job. It inherits the run's Stop marker, so later PC input from it should be refused, and Stop also cancels supervisor tasks. What can still finish is a side effect already approved and under way, or a call already sent to Windows-MCP. Code reading only.
- Phone, desktop, browser and web-job agents are not retried automatically (`agents/__init__.py`, `retry=False`), so a timeout does not repeat an action. A phone command can still finish on the device after the backend has given up.
- `mcp_hub` gates each external tool by risk. An MCP call already sent to the server cannot be recalled.
- PC control depends on `windows-mcp@0.9.1` fetched by `uv`, plus a patch in `pc_control/launch.py` that replaces its click and hides its on-screen notice. An upstream change could break either.

## 11. Voice

- Web: silence detection (600 ms end), barge-in while speaking (`web/src/voice.js`).
- Desktop daemon: local faster-whisper on CPU with the wake phrase "Slipstream"; its own comment says only English is tested and Hindi and Telugu are untested.
- Cloud speech: Sarvam or OpenAI, with guards against silence and implausible text (`voice.py`).
- Recognition accuracy, latency, noise and wake-word reliability: **not measured**.

## 12. Android and cross-device

- Own connection to the backend with 3 s reconnect; the backend refuses phone commands when offline or in PC-only mode. Event replay applies only to task streams, so reconnecting does not appear to repeat phone commands.
- `PhoneHands.type` sets the text, then **always sends `ACTION_IME_ENTER`** (Android 11+). `phone_agent.py` checks only for passwords and keys before typing. In an app whose keyboard action is Send, typing sends.
- Element numbers refer to the last snapshot, with no check that typing or ordinary taps had an effect.
- No unit or instrumented tests exist.

**Verdict:** a connected companion on paper; not shown to be a dependable one.

## 13. Reliability and performance

- Backend: 531 passed, 1 skipped.
- `core` ×3: 49 of 49. `perf` ×5: 19 of 20. The one failure returned the request line as the reply (`BadStatusLine: GET /health`), which looks like a localhost self-connect in `benchmarks/bench.py`, not a product fault. Unconfirmed.
- No-AI replies: median about 0.3–0.5 s. Restart: about 6 s. Peak memory: about 133–147 MB.
- Model latency, token use, cost and CPU: **not measured**.

## 14. Security and trust

**Good:** access token and origin checks, approvals enforced in code, credential fields refused, secrets redacted before model calls, screenshots to cloud models off by default, Send refused live.

**Concerns:** P0-1 (phone typing), P1-1 (work finishing after Stop), P1-7 (risk words). `classify_pc` decides by English, Hindi and Telugu wording: `Enviar`, `Envoyer` and Hindi `हटाएं` (delete) were classed as ordinary clicks, as were visual names like "paper plane icon".

## 15. Competitive gap

Skydive is OpenAI's voice-and-text computer control in the ChatGPT macOS app, released mid-December 2026. **Everything about it below is press reporting; OpenAI's own pages could not be read, and it was not run.** It is Mac-only at launch, so a same-machine comparison is not possible here.

| Dimension | Skydive (press) | Slipstream |
|---|---|---|
| Platform | macOS | Windows verified; Android implemented, unverified |
| Perception | live video of the desktop | accessibility tree and snapshots; screenshots optional |
| Voice | speech processed directly, real time | implemented, unverified |
| Interruption | moving the mouse takes over | **verified** at input level |
| On-screen guidance | draws annotations | not found |
| Speed | internal test: about 2 min vs 11 min previously | unmeasured |
| Model choice | unknown | implemented (OpenAI, Bedrock, compatible servers), unverified here |
| Phone | unknown | implemented, unverified |

**OSWorld 2.0** (arXiv 2606.29537) has 108 long tasks. Press and listings did not confirm Windows tasks. It was not run; no adapter exists. It is not worth attempting until a 20-task internal pack passes reliably.

**Possible advantages, and the proof each needs**

| Advantage | Proof required |
|---|---|
| Windows | pass rate on a public 20-task Windows pack |
| Your own logins and devices | the same tasks on signed-in sites, no re-login |
| Choice of model, including your own | the pack passing on two providers and one local model |
| PC and phone together | reconnect and no-duplicate tests on a real phone |
| Telugu, Hindi, English mixed | a recorded speech set with accuracy per language |

## 16. Missing capabilities

| Capability | Class | Why |
|---|---|---|
| Action verification | Essential | without it "done" means "attempted" |
| Wait for the screen to be ready | Essential | caused a live failure |
| Model-driven computer benchmark | Essential | nothing else can show accuracy |
| Dialog and focus recovery | Essential | one stuck dialog broke the next task |
| Correct or redirect mid-task | Differentiator | only Stop was found |
| On-screen highlight of the next target | Differentiator | lets users trust and correct |
| Vision fallback with clear consent | Differentiator | unlabelled UIs are invisible today |
| Learning from user corrections | Useful later | needs verification first |
| Global shortcut, updates, diagnostics export | Useful later | not audited; confirm before building |
| Plugin SDK, more agents, more integrations | Unnecessary now | adds surface before the core works |

## 17. Prioritized gaps

| ID | Sev. | Area | Now → expected | Evidence | Fix | Size | Validate |
|---|---|---|---|---|---|---|---|
| P0-1 | P0 | Phone | typing submits → submit only on approval | `PhoneHands.kt type()`, `phone_agent.py` (code; not run on a device) | separate "submit" action, gated like `enter_risk` | S | device test with a chat field |
| P1-1 | P2 | Stop | work already sent can finish after Stop → reported to the user | `agent.py execute`, `mcp_hub` (code) | say what could not be recalled | S | test with a slow fake tool |
| P1-2 | P1 | Desktop | 4 unexplained stops → cause known | live runs | log the stop reason into the result; rerun | S | 10 idle runs |
| P1-3 | P1 | Desktop | Pilot has no wait action or readiness check → waits for the window | `pc/pilot.py Action`; Calculator run 1 (the test waited a fixed 1 s) | add a readiness check | S | 20 launches |
| P1-4 | P1 | Testing | no model-driven measure → 20-task pack | `benchmarks/` | run product path on fixtures | M | pass rate per task |
| P1-5 | P1 | Verification | none → check per action | `pilot._perform`, `win_input` | read value or window state after acting | M | injected-failure tests |
| P1-6 | P1 | Perception | truncation and no vision → ranked list, fallback | `MAX_ELEMENTS`, `[:9000]`, `VISION_CLOUD` | rank interactive controls; say when cut | M | large-page fixture |
| P1-7 | P1 | Safety | wording-based risk misses → unknown icons and other languages ask | offline probe | treat unrecognised icon descriptions as unknown; widen words, including `OK` and `Continue` on send or delete dialogs (both allowed in the probe) | S | label table test |
| P1-8 | P1 | Recovery | leftover dialog blocks → dismissed or reported | live runs | detect an open modal before a task | M | live test |
| P2-1 | P2 | Android | no tests | `android/app/src` | instrumented tests for snapshot, tap, type | M | CI job |
| P2-2 | P2 | Web | no browser tests | `package.json`, CI | commit journeys with Playwright | M | CI job |
| P2-3 | P2 | Displays | second monitor untested | this audit | live test there | S | live |
| P2-4 | P1 | Safety | chat-app Send gap unverified → confirmed or ruled out, then `AGENTS.md` updated | `AGENTS.md` section 5; offline probe only | run real chat-app snapshots through `mcp_hub._gate` | M | live test with a fixture chat window |
| P3-1 | P3 | UI | small targets | crawl | enlarge where crowded | S | crawl |
| P3-3 | P3 | Test script | `pc_live` creates a temp folder before its idle check, so skipped runs leave folders | `eval/pc_live.py` | create it after the check | S | skipped run leaves nothing |
| P3-2 | P3 | Benchmark | rare start-up flake | `perf` run | retry on `BadStatusLine` | S | 100 starts |

## 18. Roadmap

| Stage | Work | Files | Acceptance |
|---|---|---|---|
| 1 Foundation | P0-1, P1-2, P1-3, P1-4 | `PhoneHands.kt`, `phone_agent.py`, `pc/`, `benchmarks/` | no ungated submit; stop cause logged; 20-task baseline exists |
| 2 Computer use | P1-5, P1-6, P1-8, P2-3 | `pc/pilot.py`, `pc/windows.py`, `agent.py` | ≥95 % correct target, ≥90 % task success on the pack |
| 3 Intelligence | run `eval/agent_eval`; unify the control paths behind one verify step; correction mid-task | `agent.py`, `router.py`, `supervisor.py` | one place where "done" is decided |
| 4 Experience | P2-2, P3-1, usability test with three people | `web/` | all three finish setup and one task unaided |
| 5 Voice and phone | microphone test set, device tests, P2-1 | `voice.py`, `desktop/voice`, `android/` | accuracy and reconnect figures published |
| 6 Speed and edge | time-to-first-action, P1-1 follow-through, chosen differentiator | | measured before and after |

Do stages 1 and 2 before anything else. No rewrite is needed: the risk gate, Stop control and benchmark runner are worth keeping.

## 19. Test results

| Command | Result |
|---|---|
| `pytest -q tests` (five parallel parts) | 531 passed, 1 skipped |
| `benchmarks/bench.py --suite core --repeat 3 --jobs 4` | 49/49 |
| `benchmarks/bench.py --suite perf --repeat 5` | 19/20 |
| `npm run build` | passed |
| `docs/audits/artifacts/ui_crawl.py` | 5 sizes, no problems found |
| `python -m eval.pc_live --now` ×3 | 14/21 executed, 3 skipped |

The tests rewrite two tracked files in `backend/eval/results/`; both were restored. Temporary folders created by today's desktop runs were removed. The first crawl used a wrong setup address and measured pages behind the setup dialog; it was fixed and rerun, and the figures here are from the rerun.

Not run: the product's own no-AI path for `open the calculator and search 30 plus 44` on a throwaway backend.

## 20. Untested and low confidence

Real AI models (planning, targeting, language), Windows-MCP, vision clicking, browser agent, microphone and speech output, any Android device, pairing over a real network, the installed Windows app window, second monitor, other DPI values, email, calendar, Groww, research quality, installers, cloud deployment, CI status on GitHub, long-running stability, CPU use.

**To close the biggest gap:** a model configured for a throwaway backend (a key in `.env`), and a period when nobody is using the PC.

## 21. Final maturity and scorecard

| Dimension | Score / 10 | Confidence | Biggest weakness |
|---|---:|---|---|
| Clicking accuracy | 4 | Low | effect never verified; choice unmeasured |
| Screen perception | 4 | Medium | truncation, not-ready reads, no vision by default |
| Computer-use reliability | 3 | Low | 14/21 live, scripted planner, possibly disturbed by input |
| Typing and keyboard | 5 | Medium | no read-back |
| Browser automation | 4 | Low | never run with a model here |
| Multi-step tasks | 3 | Low | no evidence |
| Task planning | 4 | Low | no evidence |
| Agent orchestration | 4 | Low | value of delegation unknown |
| Voice | 3 | Low | no audio test |
| Android integration | 3 | Low | ungated submit, no tests |
| User experience | 6 | Medium | needs an API key |
| Reliability | 5 | Medium | desktop control |
| **Overall maturity** | **4** | Medium | unverified core loop |

**1. How good is it at controlling a computer today?** A working prototype. It can drive simple native apps, but failed one in three executed checks even with the choices scripted.

**2. How reliable is clicking?** Pointer placement and safety guards are sound. Whether the right thing was clicked, or did anything, is unknown.

**3. Biggest weakness in the loop?** No verification of effect.

**4. Five most important missing capabilities?** Action verification; wait-for-ready; a model-driven benchmark; dialog and focus recovery; correction mid-task.

**5. Why does it feel less mature than leading products?** Several control paths behaving differently, success assumed, voice and phone unproven, and setup needing an API key.

**6. What first?** The phone submit hole, then the cause of the false-or-real stops, then the 20-task benchmark.

**7. What to stop?** New agents, integrations and redesigns until the pass rate is measured.

**8. What gets it to 8/10?** One verified control loop, ≥90 % on a published task pack with a real model on both monitors, measured voice and phone, and three non-technical users succeeding unaided.

**9. Strongest advantage?** Windows plus your own phone, your own logins and your choice of model.

**10. What would justify "competitive with Skydive"?** The same tasks, success rules and timing on both, with published per-task results. That needs a Mac for Skydive; until then the claim should not be made.

---

**Sources (press, not OpenAI):** [Al Jazeera](https://aljazeera.com/economy/2026/12/15/openai-launches-ai-interface-for-controlling-computer-by-voice), [TechStartups](https://techstartups.com/2026/12/14/openai-launches-skydive-letting-users-control-their-computers-with-voice-commands-via-chatgpt/), [Interesting Engineering](https://interestingengineering.com/ai-robotics/openai-skydive-chatgpt-desktop-control), [The AI Insider](https://theaiinsider.tech/2026/12/15/openais-skydive-lets-chatgpt-users-control-their-computers-by-voice/). OSWorld 2.0: [arXiv](https://arxiv.org/abs/2606.29537).
