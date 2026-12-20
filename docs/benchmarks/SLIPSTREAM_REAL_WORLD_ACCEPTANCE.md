# Real-world acceptance, 20 December 2026

One Windows 11 PC, two monitors. This does not show general Windows compatibility.

## Automated (no real model, no real desktop)

613 backend tests passed, 1 skipped; 8 browser tests passed; both CI lint commands passed; the web build succeeded.

## Live desktop with the real model (`gemini-3.5-flash-lite`)

| Scenario | Result |
|---|---|
| "open the calculator and search 30 plus 44", closed to start | pass, display 74, 8 s |
| Calculator already open; behind another window | pass, about 5 s |
| Calculator minimized | failed once, then pass 8 of 8 after the fix |
| Read a random code from a window on the second monitor | pass |
| Split two windows on the second monitor | pass, correct positions |
| Type a sentence into a test text box | pass, content read back |
| "close all windows", card declined | pass, 11 windows untouched |
| Press a button in a test window | pass 3 of 3 (earlier today) |
| Esc twice from outside Slipstream | stops |
| Slipstream typing Esc | does not stop |

## Not tested

Run these yourself:

- [ ] Type into Notepad and save; replace existing text
- [ ] Type into a browser box and into a Save dialog
- [ ] A read-only field: it should say failed or unconfirmed
- [ ] Click a notification while it types: typing should stop
- [ ] File Explorer: open a folder, close it
- [ ] Close an app with unsaved work: it should say the window is still open
- [ ] An app that is still starting
- [ ] "close all windows" and approve, only when nothing is unsaved
- [ ] Speak each command instead of typing it
- [ ] Correct a task halfway ("actually …")
