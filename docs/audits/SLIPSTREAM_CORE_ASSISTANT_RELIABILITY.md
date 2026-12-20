# Core assistant reliability, 20 December 2026

Windows only. Uncommitted. Android untouched.

## Problems and root causes (from the request history and logs)

| You saw | Cause |
|---|---|
| "Still working" for 40–180 s | the model saved in Settings, `gemini-3.8-flash`, took 41–181 s a call or timed out |
| "Look at my screen" did not work | the agent's screenshot was replaced by text before the model saw it, screen reading (`VISION_CLOUD`) was off, and there was no tool for it |
| Buttons not pressed | Gemini gives positions on a 0–1000 scale; they were read as pixels |
| "Clicked" when nothing was | no check after a click |
| "close edge" | the agent ended every Edge process; there was no close command |
| "Open calculator and search 2 plus 2": error 400 | the command splitter sent an OpenRouter-only field to Gemini |

## Changes

- Saved model switched to `gemini-3.5-flash-lite`, and `VISION_CLOUD=1` added to `.env` (both approved by you).
- Gemini requests give up after 30 s, without retries.
- `app/desktop_cmd.py`: reads the screen; closes, minimises, maximises, snaps and splits app windows. Common wordings run at once; other wordings reach the same code through two new model tools, `look_at_screen` and `window`.
- Closing uses the window's own close request, so apps can ask about unsaved work. Closing more than one window asks you first.
- Clicks: "press" is accepted; nothing is clicked if another app covers the spot; the result is checked against the window afterwards.

## What happens to your screen

When you ask about the screen, or ask to click something, a picture of it goes to Google Gemini. Anything visible at that moment goes too. Remove `VISION_CLOUD=1` to stop that.

## Measured on this PC, two test windows, final code

| Command | Result | Time |
|---|---|---|
| Put A on the left and B on the right | correct positions | about 3 s |
| Maximize A | maximized | about 2 s |
| Read the error in this window | exact text | 4–7 s |
| Press the Save report button | clicked and confirmed, 3 of 3 runs | 9–15 s in earlier runs |
| A vaguely worded question about the error | correct | 4–8 s |
| Close A; "I want B shut, please" | closed | 2–11 s |
| Open calculator and search 2 plus 2 | **failed 2 of 2**: Calculator opened, Windows refused typing | 7 s |

An earlier version of the script clicked nothing in two runs while saying "Clicked"; a third run passed. With the cover check and result check in place, the last three passed. The cause of those two misses was not found.

## Limits and not done

- "Changed" means the window changed, not that it changed correctly. A blinking cursor can count.
- Screen questions look at one monitor, the one with the front window.
- Screen and window wordings are matched in English only; other languages depend on the model picking the tool.
- "Close all windows" was tested with fake windows only, not on your real ones.
- Not tested: moving between monitors, unsaved-work prompts, two identical buttons in one window.
- Calculator typing fails when the request does not come from you at the keyboard or bar; not investigated further.
- Speech: the recogniser's text in the log mostly matched plain commands; "On GitHub search for." looks cut off. End-of-speech timing was not examined.
- Not done from the brief: execution-state labels, progress display, "unconfirmed shown as failed", new benchmark cases, timing breakdown per step.

## Next phase, same day

Where this differs from the sections above, this is the newer result.

### Calculator and keyboard

| Finding | Fix |
|---|---|
| Calculator has two windows with the same name; the hidden inner one was picked and cannot take focus | pick the visible frame; the shared window list skips hidden ones too |
| Keys sent while it woke from minimized were lost | type only once the display reads 0 |
| Slipstream's own two Esc presses triggered its "Esc twice" stop | its keys are marked and ignored; your Esc still stops it |
| Success was claimed from keys sent | the display must show the right number |
| Text could continue into another window if focus moved | typing stops and reports it |

One unexplained miss: with Calculator already open, one early run showed 0.0105 instead of 4. The display check reported it.

### One meaning of success

Steps are now `done`, `failed` or `unconfirmed`, and the task takes the worst. Used by window commands, vision clicks, Calculator, the pilot, and Windows-MCP `pc_click`/`pc_type` (the window must change). A pilot result that cannot be verified is no longer a failure. The agent is told to use the checked pilot (`drive_pc_app`) for work inside apps.

This is a shared outcome, not the full record the brief lists (target identity, evidence, timing per step). "Changed" does not prove the right change. `pc_shortcut`, scrolling and browser-agent steps are not checked.

### Task status

The live steps show "Waiting for the AI model" while a request is out. The bar shows how long it has waited instead of "Still working". There are no separate Understanding, Planning or Verifying states, and no unconfirmed colour.

### Benchmark

No score exists for this code. The first attempt used a used-up key (my mistake). The second hit Google "busy" errors and a lost connection and is invalid (`computer-use-20261220-202*-final2`), although its file says 7 of 28. The last valid figures are 31/54 before and 41/54 after the first fixes, both on older code. The benchmark reads only the `.env` key.
