"""Same recordings, three systems — Voice AI benchmark comparison.

  A  Base Saaras          : Sarvam Saaras STT, auto language, nothing else. Contact matching = what a typical
                            assistant does: exact contact-name match, first hit wins.
  B  + contact keyterms   : Saaras biased with the user's contact names/aliases (keyterms). Same naive matching.
  C  Slipstream harness      : B + script-agnostic phonetic name correction + safe entity resolution
                            (ambiguous names are asked about, never guessed).

Metrics per system:
  WER*            word error rate after script-agnostic normalisation (Telugu/Devanagari/Latin compared fairly)
  Name found      the person the user meant was identified (or the system asked to disambiguate)
  Right person    the action would go to exactly the right contact
  Wrong person    the action would go to the WRONG contact  <- the dangerous one
  Asked           the system stopped to ask "which Raj?"

Usage:
  1. Record clips with the phone app or any recorder: eval/clips/c01.wav ... c25.wav (16 kHz mono WAV ideal;
     m4a/mp3 also accepted). Lines to read: eval/SCRIPT.md
  2. Set SARVAM_API_KEY in .env
  3. .venv/Scripts/python eval/run_benchmark.py            (results cached in eval/results/, --fresh to redo)
  -> eval/report.md and eval/report.html
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_eval_"))  # isolated demo contacts

from app import db, memory, names, seed, voice  # noqa: E402
from eval.clips import CLIPS  # noqa: E402

ARMS = {
    "A": ("Base Saaras", dict(use_keyterms=False, correct=False)),
    "B": ("+ contact keyterms", dict(use_keyterms=True, correct=False)),
    "C": ("Slipstream harness", dict(use_keyterms=True, correct=True)),
}
AUDIO_EXT = (".wav", ".m4a", ".mp3", ".ogg", ".webm", ".aac", ".flac")
MIME = {".wav": "audio/wav", ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".webm": "audio/webm",
        ".aac": "audio/aac", ".flac": "audio/flac"}


def norm_words(text: str) -> list[str]:
    return [names.phon(w) for w in names.WORD.findall(names.to_latin(text)) if names.phon(w)]


def wer(ref: str, hyp: str) -> float:
    r, h = norm_words(ref), norm_words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(1, len(r))


def naive_resolve(text: str) -> tuple[set[str], set[str]]:
    """Typical assistant: exact contact-name tokens, first contact wins, no aliases/nicknames, never asks."""
    toks = [w.lower() for w in names.WORD.findall(names.to_latin(text))]
    joined = " ".join(toks)
    chosen: set[str] = set()
    people = sorted(memory.list_entities("person"), key=lambda e: e["canonical_name"])
    used_first: set[str] = set()
    for e in people:
        full = e["canonical_name"].lower()
        if full in joined:
            chosen.add(e["id"]); used_first.add(full.split()[0])
    for e in people:
        first = e["canonical_name"].split()[0].lower()
        if first in toks and first not in used_first:
            chosen.add(e["id"]); used_first.add(first)   # first match wins -> may be the wrong Raj
    return chosen, set()


def harness_resolve(text: str) -> tuple[set[str], set[str]]:
    _, hits = names.find_names(text)
    chosen, asked = set(), set()
    for h in hits:
        (asked if h.ambiguous else chosen).update(h.entity_ids)
    return chosen, asked


def score(expect: list[str], chosen: set[str], asked: set[str]) -> dict:
    exp = set(expect)
    right = exp <= chosen and not (chosen - exp)
    wrong = bool(chosen - exp)
    asked_ok = bool(exp & asked) and not wrong
    found = exp <= (chosen | asked)
    return {"right": right, "wrong": wrong, "asked": asked_ok, "found": found}


async def transcribe_cached(arm: str, clip_id: str, path: Path, fresh: bool) -> dict:
    cache = HERE / "results" / arm / f"{clip_id}.json"
    if cache.exists() and not fresh:
        return json.loads(cache.read_text(encoding="utf-8"))
    opts = ARMS[arm][1]
    res = await voice.transcribe(path.read_bytes(), path.name, MIME.get(path.suffix, "audio/wav"), None, **opts)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


async def main(fresh: bool) -> None:
    db.conn()
    seed.seed()
    clip_dir = HERE / "clips"
    rows = []
    for cid, ref, expect, tags in CLIPS:
        path = next((clip_dir / f"{cid}{ext}" for ext in AUDIO_EXT if (clip_dir / f"{cid}{ext}").exists()), None)
        if not path:
            continue
        row = {"id": cid, "ref": ref, "expect": expect, "tags": tags, "audio": path.name, "arms": {}}
        for arm in ARMS:
            res = await transcribe_cached(arm, cid, path, fresh)
            text = res["text"]
            chosen, asked = (harness_resolve if arm == "C" else naive_resolve)(text)
            row["arms"][arm] = {"text": text, "raw": res.get("raw_text", text), "wer": wer(ref, text),
                                **score(expect, chosen, asked),
                                "chosen": sorted(chosen), "asked_ids": sorted(asked)}
        rows.append(row)
        print(cid, " | ".join(f"{a}: {'✔' if r['right'] else ('?' if r['asked'] else ('✘' if r['wrong'] else '·'))}"
                              for a, r in row["arms"].items()))
    if not rows:
        print(f"No recordings found in {clip_dir}. Record c01..c25 (see eval/SCRIPT.md).")
        return
    summary = {}
    for arm, (label, _) in ARMS.items():
        rs = [r["arms"][arm] for r in rows]
        n = len(rs)
        summary[arm] = {"label": label, "n": n, "wer": sum(r["wer"] for r in rs) / n,
                        "found": sum(r["found"] for r in rs), "right": sum(r["right"] for r in rs),
                        "wrong": sum(r["wrong"] for r in rs), "asked": sum(r["asked"] for r in rs)}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "summary.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False,
                                                              indent=1), encoding="utf-8")
    write_reports(summary, rows)


def write_reports(summary: dict, rows: list[dict]) -> None:
    n = rows and len(rows)
    md = ["# Slipstream — same recordings, three systems", "",
          f"{n} real voice commands (Telugu/Hindi/English code-mixed, Indian names). Contacts: demo address book.", "",
          "| System | WER* ↓ | Name found ↑ | Right person ↑ | **Wrong person ↓** | Asked “which one?” |",
          "|---|---|---|---|---|---|"]
    for arm, s in summary.items():
        md.append(f"| {arm}. {s['label']} | {s['wer']:.1%} | {s['found']}/{n} | {s['right']}/{n} | **{s['wrong']}/{n}** | {s['asked']}/{n} |")
    md += ["", "*WER after script-agnostic normalisation (Telugu, Devanagari and Latin spellings compared by sound).",
           "", "## Per clip", "", "| Clip | Said | A | B | C (Slipstream) |", "|---|---|---|---|---|"]
    mark = lambda r: "✔" if r["right"] else ("❓ asked" if r["asked"] else ("✘ WRONG" if r["wrong"] else "· missed"))  # noqa: E731
    for r in rows:
        md.append(f"| {r['id']} | {r['ref']} | " + " | ".join(f"{mark(r['arms'][a])}<br>`{r['arms'][a]['text']}`" for a in ARMS) + " |")
    (HERE / "report.md").write_text("\n".join(md), encoding="utf-8")

    cards = "".join(
        f"<div class=stat><span>{html.escape(s['label'])}</span><b>{s['right']}/{n}</b><em>right person</em>"
        f"<i class={'bad' if s['wrong'] else 'good'}>{s['wrong']} wrong-person</i><small>WER {s['wer']:.0%}</small></div>"
        for s in summary.values())
    trs = "".join(
        f"<tr><td>{r['id']}<br><audio controls preload=none src='clips/{html.escape(r['audio'])}'></audio></td>"
        f"<td>{html.escape(r['ref'])}</td>" +
        "".join(f"<td class={'ok' if r['arms'][a]['right'] else ('ask' if r['arms'][a]['asked'] else ('bad' if r['arms'][a]['wrong'] else 'miss'))}>"
                f"<b>{mark(r['arms'][a])}</b><br>{html.escape(r['arms'][a]['text'])}</td>" for a in ARMS) + "</tr>"
        for r in rows)
    page = f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Slipstream voice benchmark</title><style>
body{{font-family:Segoe UI,system-ui,sans-serif;background:#0e1116;color:#e8ebf0;margin:0;padding:24px 16px;max-width:1200px;margin:auto}}
h1{{font-size:24px}} .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:18px 0}}
.stat{{background:#171b22;border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:4px}}
.stat b{{font-size:34px}} .stat span{{color:#8b94a5}} .stat em{{color:#8b94a5;font-style:normal}} i.bad{{color:#ef5350}} i.good{{color:#2fbf71}}
table{{width:100%;border-collapse:collapse;font-size:13px}} td,th{{border-bottom:1px solid #2a313d;padding:8px;vertical-align:top;text-align:left}}
td.ok b{{color:#2fbf71}} td.bad b{{color:#ef5350}} td.ask b{{color:#f2a93b}} td.miss b{{color:#8b94a5}} audio{{width:160px;height:28px}}
.wrap{{overflow-x:auto}}</style>
<h1>Same recordings, three systems</h1><p style="color:#8b94a5">{n} real code-mixed voice commands with Indian names.
“Wrong person” = the assistant would message the wrong contact.</p><div class=grid>{cards}</div>
<div class=wrap><table><tr><th>Clip</th><th>Said</th>{''.join(f'<th>{html.escape(s["label"])}</th>' for s in summary.values())}</tr>{trs}</table></div>"""
    (HERE / "report.html").write_text(page, encoding="utf-8")
    print("\n" + "\n".join(md[:4 + len(summary)]))
    print(f"\nWrote {HERE / 'report.md'} and {HERE / 'report.html'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="ignore cached transcripts")
    asyncio.run(main(ap.parse_args().fresh))
