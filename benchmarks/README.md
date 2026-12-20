# Slipstream benchmarks

Tasks run against a throwaway backend with an empty data folder, and success is checked through the API, not by trusting
the agent's words. Run with the backend's Python (`backend/.venv`):

    python benchmarks/bench.py                          # smoke
    python benchmarks/bench.py --suite core --repeat 3  # regression, plus the existing evals and safety tests
    python benchmarks/bench.py --suite safety           # hard gate: any failure exits 1
    python benchmarks/bench.py --suite perf --repeat 5  # one task at a time, for timing
    python benchmarks/bench.py --compare old.json new.json

`--model` lets your configured AI service through (costs money) and adds the model tasks. `--desktop` also runs
`backend/eval/pc_live.py`, which moves the real mouse. Results go to `benchmarks/results/` (not committed).
Add a task in `tasks.json`.

## Baseline (20 December 2026, commit 70b7e01)

Windows 11 (build 26300), i7-11800H, 16 threads, 15.7 GB RAM, Python 3.11.9, Node 22.18. AI service off.

| Check | Result |
|---|---|
| Backend tests (before the benchmark's own tests) | 529 passed, 1 skipped |
| Core suite, 3 runs each | 45 of 49 runs; the 4 failures were a wrong check (memory.update) and a Windows encoding crash in the runner's call of memory_eval, both fixed and rerun green |
| Rule-handled requests, median (perf, 5 runs, one at a time) | 0.20 to 0.23 s |
| Restart of the backend, including a task | about 5.6 to 6.1 s |
| Backend peak memory | about 133 MB (child processes not counted) |
| Memory eval | hit@1 100% on 30 questions, 0 stale, 0 injected facts recalled, p95 2.7 ms |

Not measured: anything needing the AI service (agent quality, approvals on real sends, token use, cost), desktop control,
browser automation on live pages, voice with a real microphone, Android, email, calendar, installer.

## Capability check

| Area | State on this date |
|---|---|
| Memory save, recall, correct, delete, survive restart | Verified by benchmark |
| Reminders and schedules through the API, survive restart | Verified by benchmark |
| Access code, foreign-website refusal | Verified by benchmark |
| Approval dialog in the web app | Verified in a headless browser with inserted test cards |
| Setup, settings, pages, themes | Verified in a headless browser |
| Agent loop, supervisor, approvals, browser safety | Unit tests with stand-in models only |
| Desktop control | Manual script exists (`pc_live`), not run |
| Voice, Android, email, calendar, live browser, installer | Not run |

## Biggest problems found

1. A message sent by clicking Send inside a desktop chat app is not yet caught by approvals (stated in AGENTS.md).
2. With no AI service, a request the rules don't recognise becomes a web search, and a page snippet is shown as the answer.
3. Nothing checks automatically that a desktop, browser, voice or phone action really happened.
4. Token use and cost are not recorded, so speed and cost cannot be tuned against each other.
5. The backend takes several seconds to restart, and switching phone access restarts it.

## Skydive comparison

Not run: no access to Skydive. No figures are claimed for it.
