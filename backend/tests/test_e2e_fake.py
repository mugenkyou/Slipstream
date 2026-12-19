"""End-to-end supervisor test with a scripted LLM (no API keys needed).

Exercises: planning -> parallel dispatch (memory + browser + research run concurrently) -> clarification
("which Raj?") -> real headless browser on the demo tracker -> document (.pptx) -> approval-gated WhatsApp
handoff -> synthesis + memory proposals.

Run:  .venv/Scripts/python -m pytest -q tests/test_e2e_fake.py   (needs the backend serving /demo/tracker on :8080
      or set TRACKER_URL)
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="equal_test_")
os.environ["BROWSER_HEADLESS"] = "1"
os.environ["LLM_PROVIDERS"] = "fake"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import approvals, db, llm as llm_pkg, seed  # noqa: E402
from app.agents import browser_agent, comms_agent, document_agent, memory_agent, research_agent  # noqa: E402
from app.events import bus  # noqa: E402
from app.supervisor import Plan, PlanStep, Synthesis, MemoryProposal, supervisor  # noqa: E402

TRACKER = os.getenv("TRACKER_URL", "http://127.0.0.1:8080/demo/tracker")


class FakeProvider:
    name = "fake"

    def __init__(self):
        self.browser_step = 0
        self.calls: list[str] = []

    def configured(self):
        return True

    async def text(self, prompt, tier):
        return "ok"

    async def json(self, prompt, model, tier):
        n = model.__name__
        self.calls.append(n)
        await asyncio.sleep(0.05)
        if n == "Plan":
            return Plan(language="te-IN", intent_english="Status report on Atlas for Raj", steps=[
                PlanStep(id="s1", agent="memory", title="Recall Raj and Atlas", instruction="Resolve Raj; find Atlas context"),
                PlanStep(id="s2", agent="browser", title="Read sprint tracker", instruction=f"Open {TRACKER} and read blockers"),
                PlanStep(id="s3", agent="research", title="UPI launch context", instruction="Research UPI app launch checklist"),
                PlanStep(id="s4", agent="document", title="Build status deck", instruction="Sprint status deck",
                         depends_on=["s1", "s2", "s3"]),
                PlanStep(id="s5", agent="comms", title="WhatsApp Raj", instruction="Send deck to Raj", depends_on=["s1", "s4"]),
            ])
        if n == "MemoryQuery":
            return memory_agent.MemoryQuery(person_names=["Raj"], search_queries=["Project Atlas tracker"])
        if n == "Queries":
            return research_agent.Queries(queries=["UPI app launch checklist India"])
        if n == "Finding":
            return research_agent.Finding(summary="UPI apps need NPCI certification before launch [1].",
                                          key_points=["NPCI sandbox certification required [1]"], used_sources=[1], gaps=[])
        if n == "BrowserAction":
            self.browser_step += 1
            if self.browser_step == 1:
                return browser_agent.BrowserAction(thought="Board visible; ATL-141 is blocked", action="note",
                                                   text="ATL-141 (Raj Kumar) blocked on NPCI sandbox credentials")
            return browser_agent.BrowserAction(thought="Have what I need", action="done",
                                               text="2 blocked issues: ATL-141 (NPCI creds), ATL-151 (Redmi crash)")
        if n == "Deck":
            return document_agent.Deck(title="Atlas Sprint 14 Status", subtitle="Generated test deck",
                                       slides=[document_agent.Slide(title="Blockers", bullets=["ATL-141 NPCI creds"])],
                                       report_markdown="# Atlas\n- ATL-141 blocked\n\n## Sources\n- tracker")
        if n == "Draft":
            return comms_agent.Draft(recipient_names=["Raj", "Ankit"], channel="email", language="en-IN",
                                     subject="Atlas sprint 14 status", message="Hi both, sprint deck attached.",
                                     attach_files=True)
        if n == "Synthesis":
            return Synthesis(spoken="రాజ్ కుమార్ కి డెక్ పంపడానికి సిద్ధంగా ఉంది.", details_markdown="done",
                             memory_proposals=[MemoryProposal(content="Raj Kumar is blocked on NPCI sandbox credentials",
                                                              person_name="Raj Kumar")])
        raise AssertionError(f"unexpected model {n}")


def test_full_flow():
    asyncio.run(_flow())


async def _flow():
    fake = FakeProvider()
    llm_pkg.llm.providers = [fake]
    db.conn()
    seed.seed(force=True)

    async def no_net(client, q):
        return [{"title": "NPCI UPI guidelines", "url": "https://www.npci.org.in/", "snippet": "certification..."}]
    research_agent.search = no_net  # keep the test hermetic for research

    q = bus.subscribe("*")
    seen_parallel: set[str] = set()
    running_roles: set[str] = set()
    decisions = []

    task = supervisor.submit("రాజ్ కి Atlas status deck పంపు", source="voice", language="te-IN")
    deadline = asyncio.get_running_loop().time() + 120
    while True:
        ev = await asyncio.wait_for(q.get(), timeout=max(1, deadline - asyncio.get_running_loop().time()))
        if ev["task_id"] != task["id"]:
            continue
        if ev["type"] == "agent.status":
            run = db.get("agent_runs", "id", ev["agent_id"])
            if ev["data"]["status"] == "RUNNING":
                running_roles.add(run["role"])
                seen_parallel.add(run["role"]) if len(running_roles) > 1 else None
            elif ev["data"]["status"] in ("COMPLETED", "FAILED", "SKIPPED", "CANCELLED"):
                running_roles.discard(run["role"])
        if ev["type"] == "approval.requested":
            a = ev["data"]
            if a["kind"] == "clarification" and a["payload"].get("slot") == "email":
                # placeholder: Ankit has no email on file -> user types it
                approvals.decide(a["id"], True, payload={"value": "ankit.sharma@example.com"})
            elif a["kind"] == "clarification":
                assert {o["label"] for o in a["options"]} >= {"Raj Kumar", "Raj Malhotra"}, a["options"]
                choice = next(o["id"] for o in a["options"] if o["label"] == "Raj Kumar")
                approvals.decide(a["id"], True, choice=choice)
            else:
                assert a["payload"]["message"]
                approvals.decide(a["id"], True)
            decisions.append(a["kind"])
        if ev["type"] == "task.completed":
            break

    t = db.get("tasks", "id", task["id"])
    runs = {r["role"]: r for r in db.query("SELECT * FROM agent_runs WHERE task_id = ?", [task["id"]])}
    for role, r in runs.items():
        print(role, r["status"], r["error"] or (r["output"] or {}).get("summary"))
    assert t["status"] == "COMPLETED", t
    assert all(r["status"] == "COMPLETED" for r in runs.values()), {k: (v["status"], v["error"]) for k, v in runs.items()}
    assert {"memory", "browser", "research"} & seen_parallel, "independent workers should overlap"
    assert decisions.count("clarification") >= 1 and "approval" in decisions
    assert runs["memory"]["output"]["people"][0]["name"] == "Raj Kumar"
    # email not configured in tests -> honest hand-off as a mailto draft, never "sent"
    assert runs["comms"]["output"]["status"] == "handed_off"
    link = runs["comms"]["output"]["handoffs"][0]["link"]
    assert link.startswith("mailto:raj.kumar@example.com,ankit.sharma@example.com"), link
    ankit = db.get("entities", "id", "ent_ankit")
    assert ankit["identifiers"].get("email") == "ankit.sharma@example.com", "typed email should be remembered"
    files = runs["document"]["output"]["files"]
    assert any(f["kind"] == "pptx" for f in files)
    assert Path(next(a["path"] for a in db.query("SELECT * FROM artifacts WHERE kind='pptx'"))).stat().st_size > 10_000
    assert any(a["kind"] == "screenshot" for a in db.query("SELECT kind FROM artifacts"))
    assert db.query("SELECT * FROM memories WHERE status='proposed'"), "synthesis should propose memories"
    assert t["result"]["spoken"]
    from app import browser_runtime
    await browser_runtime.shutdown()


if __name__ == "__main__":
    test_full_flow()
    print("E2E OK")


def test_consumer_steps_wait_for_producers_even_if_planner_forgot():
    from app.supervisor import Plan, PlanStep, validate_plan
    plan = Plan(language="en-IN", intent_english="x", steps=[
        PlanStep(id="s1", agent="memory", title="m", instruction="m"),
        PlanStep(id="s2", agent="research", title="r", instruction="r"),
        PlanStep(id="s3", agent="document", title="d", instruction="d"),
        PlanStep(id="s4", agent="comms", title="c", instruction="c")])
    out = validate_plan(plan)
    assert out.steps[2].depends_on == ["s1", "s2"]
    assert out.steps[3].depends_on == ["s1", "s2", "s3"]
