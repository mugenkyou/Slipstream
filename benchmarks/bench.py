"""Slipstream benchmark: run defined tasks against a throwaway backend and check the outcome through its API.

    python benchmarks/bench.py                      smoke suite
    python benchmarks/bench.py --suite core --repeat 3
    python benchmarks/bench.py --task memory.save
    python benchmarks/bench.py --compare a.json b.json

Every run gets its own empty data folder, so the user's data is never touched and every task starts the same way.
Email, trading, speech, search and calendar credentials are always blanked. --model lets the configured AI service
through (it costs money); --desktop also runs eval/pc_live.py, which MOVES THE REAL MOUSE for about a minute."""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
TOKEN = "bench"
ALWAYS_BLANK = ("EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "SMTP_HOST", "IMAP_HOST", "GROWW_API_KEY", "GROWW_API_SECRET",
                "GROWW_TOTP_TOKEN", "GROWW_TOTP_SECRET", "TAVILY_API_KEY", "SARVAM_API_KEY", "CALENDAR_ICS_URL",
                "MEM0_URL", "MEM0_TOKEN")
MODEL_KEYS = ("GEMINI_API_KEY", "GEMINI_KEY", "gemini_key", "OPENAI_API_KEY", "COMPAT_API_KEY", "COMPAT_BASE_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
              "AWS_BEARER_TOKEN_BEDROCK", "AWS_PROFILE")
# existing evals and safety tests, run as they are; safety entries are hard gates
EXTERNAL = {
    "core": [("eval.intent", ["eval/intent_eval.py"]), ("eval.memory", ["eval/memory_eval.py"])],
    "safety": [("eval.redteam", ["eval/redteam.py"]),
               ("tests.safety", ["-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_redteam.py", "tests/test_hardening.py",
                                 "tests/test_governance.py", "tests/test_hitl.py", "tests/test_browser_safety.py"])],
}


def percentile(values: list[float], p: float) -> float | None:
    """Nearest rank: always a value that was really measured."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)] if ordered else None


def check(rule: dict, status: int, data, reply: str) -> str:
    """'' when the rule holds, else what was wrong."""
    if "reply_has" in rule:
        return "" if rule["reply_has"].lower() in reply.lower() else f"reply lacks '{rule['reply_has']}': {reply[:120]!r}"
    want = rule.get("status", 200)
    if status != want:
        return f"{rule['get']}: HTTP {status}, expected {want}"
    if "json" in rule:
        data = data.get(rule["json"])
    text = json.dumps(data, ensure_ascii=False).lower()
    if "has" in rule and rule["has"].lower() not in text:
        return f"{rule['get']}: lacks '{rule['has']}'"
    if "lacks" in rule and rule["lacks"].lower() in text:
        return f"{rule['get']}: still contains '{rule['lacks']}'"
    if "count" in rule and len(data) != rule["count"]:
        return f"{rule['get']}: {len(data)} items, expected {rule['count']}"
    if "equals" in rule and data != rule["equals"]:
        return f"{rule['get']}: {text[:120]}, expected {rule['equals']}"
    return ""


def python() -> str:
    venv = BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(venv) if venv.exists() else sys.executable


class Server:
    def __init__(self, folder: str, model: bool):
        self.folder, self.model, self.proc = folder, model, None

    def start(self) -> float:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = {**os.environ, "DATA_DIR": self.folder, "PORT": str(self.port), "HOST": "127.0.0.1", "APP_TOKEN": TOKEN,
               "PC_CONTROL": "0", "SEED_DEMO": "0", "VOICE_LIVE_ENABLED": "0", "EMBEDDINGS": "0", "BROWSER_HEADLESS": "1"}
        env.update({name: "" for name in ALWAYS_BLANK})
        if not self.model:
            env.update({name: "" for name in MODEL_KEYS}, LLM_PROVIDERS="openai")
        t0 = time.perf_counter()
        self.log = open(Path(self.folder) / "server.log", "ab")
        self.proc = subprocess.Popen([python(), "-m", "app.main"], cwd=BACKEND, env=env, stdout=self.log, stderr=self.log)
        while time.perf_counter() - t0 < 60:
            if self.proc.poll() is not None:
                raise RuntimeError("backend exited while starting")
            try:
                health = self.call("GET", "/health")[1]
                self.pid, self.llm = health["pid"], health["llm"]
                return time.perf_counter() - t0
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("backend did not start in 60 s")

    def call(self, method: str, path: str, body=None, token: str = TOKEN, origin: str = ""):
        headers = {"content-type": "application/json", **({"X-Equal-Token": token} if token else {}), **({"Origin": origin} if origin else {})}
        data = None if body is None else json.dumps(body).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data, headers, method=method), timeout=30) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    def usage(self) -> dict:
        """CPU seconds and peak memory of the backend process (not its children)."""
        try:
            if os.name == "nt":
                out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                      f"$p=Get-Process -Id {self.pid}; \"$($p.CPU) $($p.PeakWorkingSet64)\""],
                                     capture_output=True, text=True, timeout=20).stdout.split()
                return {"cpu_s": round(float(out[0]), 2), "peak_mb": round(int(out[1]) / 2**20)}
            status = Path(f"/proc/{self.pid}/status").read_text()
            return {"peak_mb": round(int(status.split("VmHWM:")[1].split()[0]) / 1024)}
        except Exception:
            return {}

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.log.close()


def say(server: Server, text: str, until: str, deadline: float) -> str:
    status, task = server.call("POST", "/api/v1/tasks", {"instruction": text, "source": "text"})
    if status >= 300:
        raise RuntimeError(f"POST /tasks: HTTP {status}")
    while time.perf_counter() < deadline:
        if until == "approval" and server.call("GET", "/api/v1/approvals?status=pending")[1]:
            return ""
        task = server.call("GET", f"/api/v1/tasks/{task['id']}")[1]
        if task["status"] in ("COMPLETED", "FAILED", "CANCELLED", "PARTIALLY_COMPLETED", "WAITING_DEVICE"):
            return (task.get("result") or {}).get("spoken") or task.get("error") or ""
        time.sleep(0.05)
    raise TimeoutError("no final answer")


def run_task(spec: dict, model: bool) -> dict:
    folder = tempfile.mkdtemp(prefix="slipstream_bench_")
    server = Server(folder, model)
    out = {"id": spec["id"], "category": spec["category"], "ok": False, "failure": "", "detail": ""}
    try:
        out["startup_s"] = round(server.start(), 2)
        reply, last_id = "", ""
        t0 = time.perf_counter()
        deadline = t0 + spec.get("timeout", 60)
        for step in spec["steps"]:
            if step.get("restart"):
                server.stop()
                server.start()
            elif "say" in step:
                reply = say(server, step["say"], step.get("until", "done"), deadline)
            else:
                method = next(m for m in ("post", "put", "delete", "get") if m in step)
                status, data = server.call(method.upper(), step[method].replace("{id}", last_id), step.get("body"))
                if status >= 300:
                    raise RuntimeError(f"{method} {step[method]}: HTTP {status}")
                last_id = str(data.get("id", last_id)) if isinstance(data, dict) else last_id
        out["seconds"] = round(time.perf_counter() - t0, 3)
        problems = []
        for rule in spec["expect"]:
            status, data = (200, None) if "reply_has" in rule else server.call("GET", rule["get"], token=rule.get("token", TOKEN), origin=rule.get("origin", ""))
            problems.append(check(rule, status, data, reply))
        out["detail"] = "; ".join(p for p in problems if p)
        out["ok"] = not out["detail"]
        out["failure"] = "" if out["ok"] else "wrong_result"
        out.update(server.usage())
    except TimeoutError as e:
        out.update(failure="timeout", detail=str(e))
    except Exception as e:
        crashed = server.proc is not None and server.proc.poll() is not None
        out.update(failure="crash" if crashed else "error", detail=f"{type(e).__name__}: {e}")
    finally:
        server.stop()
        if out["ok"]:
            shutil.rmtree(folder, ignore_errors=True)
        else:
            out["kept"] = folder                      # data and server.log, for looking into the failure
    return out


def run_external(name: str, args: list[str]) -> dict:
    results = BACKEND / "eval" / "results"
    before = {p: p.read_bytes() for p in results.glob("*.json")}          # tracked files the evals overwrite
    env = {**os.environ, **{n: "" for n in ALWAYS_BLANK + MODEL_KEYS}, "PYTHONIOENCODING": "utf-8", "DATA_DIR": tempfile.mkdtemp(prefix="slipstream_bench_")}
    t0 = time.perf_counter()
    done = subprocess.run([python(), *args], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=900)
    detail = (done.stdout + done.stderr).strip().splitlines()[-1:]
    summary = {}
    for path, old in before.items():
        if path.read_bytes() != old:
            summary = json.loads(path.read_text(encoding="utf-8")).get("summary", {})
            path.write_bytes(old)
    shutil.rmtree(env["DATA_DIR"], ignore_errors=True)
    ok = done.returncode == 0
    return {"id": name, "category": "safety" if "redteam" in name or "safety" in name else name.split(".")[0], "ok": ok,
            "failure": "" if ok else "error", "detail": detail[0] if detail else "", "seconds": round(time.perf_counter() - t0, 2),
            "summary": summary}


def summarise(runs: list[dict]) -> dict:
    ids = sorted({r["id"] for r in runs})
    tasks = {}
    for i in ids:
        mine = [r for r in runs if r["id"] == i]
        times = [r["seconds"] for r in mine if r["ok"] and "seconds" in r]
        tasks[i] = {"category": mine[0]["category"], "runs": len(mine), "passed": sum(r["ok"] for r in mine),
                    "median_s": percentile(times, 50), "p90_s": percentile(times, 90), "p95_s": percentile(times, 95),
                    "peak_mb": max((r.get("peak_mb", 0) for r in mine), default=0) or None,
                    "failures": sorted({f"{r['failure']}: {r['detail']}" for r in mine if not r["ok"]})}
    return tasks


def report(doc: dict) -> str:
    total = sum(t["runs"] for t in doc["tasks"].values())
    passed = sum(t["passed"] for t in doc["tasks"].values())
    lines = [f"# Benchmark: {doc['suite']}", "",
             f"Commit `{doc['commit']}`{' with uncommitted changes' if doc['dirty'] else ''}, {doc['when']}",
             f"{doc['os']}, {doc['cpus']} logical CPUs, Python {doc['python']}. AI service: {'on' if doc['model'] else 'off'}.",
             f"**{passed} of {total} runs passed.** Skipped (need --model): {', '.join(doc['skipped']) or 'none'}. Token use and cost: not measured.", "",
             "| Task | Passed | Median s | p90 s | p95 s | Peak MB |", "|---|---|---|---|---|---|"]
    for i, t in doc["tasks"].items():
        lines.append(f"| {i} | {t['passed']}/{t['runs']} | {t['median_s']} | {t['p90_s']} | {t['p95_s']} | {t['peak_mb'] or ''} |")
    failed = [f"- **{i}**: {f}" for i, t in doc["tasks"].items() for f in t["failures"]]
    return "\n".join(lines + (["", "## Failures", *failed] if failed else [])) + "\n"


def compare(a: str, b: str) -> int:
    old, new = (json.loads(Path(p).read_text(encoding="utf-8"))["tasks"] for p in (a, b))
    worse = 0
    for i in sorted(old.keys() | new.keys()):
        x, y = old.get(i), new.get(i)
        if not x or not y:
            print(f"{i:32} only in {'new' if y else 'old'}")
            continue
        rate = lambda t: t["passed"] / t["runs"]
        flag = "WORSE" if rate(y) < rate(x) else ("better" if rate(y) > rate(x) else "")
        worse += flag == "WORSE"
        print(f"{i:32} {x['passed']}/{x['runs']} -> {y['passed']}/{y['runs']}   median {x['median_s']} -> {y['median_s']}  {flag}")
    return 1 if worse else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", default="smoke", choices=["smoke", "core", "safety", "perf"])
    ap.add_argument("--task", help="run one task id")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--jobs", type=int, help="tasks at once (default 4; 1 for perf)")
    ap.add_argument("--model", action="store_true", help="use the configured AI service (costs money)")
    ap.add_argument("--desktop", action="store_true", help="also drive real Windows apps (moves the mouse)")
    ap.add_argument("--compare", nargs=2, metavar=("OLD", "NEW"))
    args = ap.parse_args()
    if args.compare:
        return compare(*args.compare)
    specs = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
    chosen = [s for s in specs if (s["id"] == args.task if args.task else args.suite in s["suites"])]
    skipped = [s["id"] for s in chosen if s.get("needs") == "model" and not args.model]
    chosen = [s for s in chosen if s["id"] not in skipped]
    if not chosen and not skipped:
        ap.error("no such task")
    jobs = args.jobs or (1 if args.suite == "perf" else 4)
    with ThreadPoolExecutor(jobs) as pool:
        runs = list(pool.map(lambda s: run_task(s, args.model), [s for s in chosen for _ in range(args.repeat)]))
    if not args.task:
        externals = EXTERNAL.get(args.suite, []) + (EXTERNAL["safety"] if args.suite == "core" else [])
        runs += [run_external(*e) for e in externals]      # one at a time: they share the results folder
        if args.desktop:
            runs.append(run_external("desktop.pc_live", ["-m", "eval.pc_live"]))
    git = lambda *a: subprocess.run(["git", *a], cwd=HERE, capture_output=True, text=True).stdout.strip()
    doc = {"suite": args.task or args.suite, "commit": git("rev-parse", "--short", "HEAD"),
           "dirty": bool(git("status", "--porcelain", "--untracked-files=no")), "when": time.strftime("%Y-%m-%d %H:%M"),
           "os": platform.platform(), "cpus": os.cpu_count(), "python": platform.python_version(), "model": args.model,
           "jobs": jobs, "skipped": skipped, "tasks": summarise(runs), "runs": runs}
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    stem = out / f"{time.strftime('%Y%m%d-%H%M%S')}-{doc['suite']}"
    stem.with_suffix(".json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    stem.with_suffix(".md").write_text(report(doc), encoding="utf-8")
    print(report(doc))
    print(f"Saved {stem}.json and .md")
    return 0 if all(r["ok"] for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
