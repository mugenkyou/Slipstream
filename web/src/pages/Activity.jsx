import { useState } from "react";
import { api, signed } from "../api.js";
import { Empty, Page, ago, fmtClock, useApi } from "../ui.jsx";

export const LIVE = new Set(["CREATED", "PLANNING", "RUNNING", "SYNTHESIZING"]);
const FILTERS = [["all", "All"], ["live", "Running"], ["wait", "Waiting"], ["done", "Completed"], ["failed", "Failed"]];

// One plain word for where a request stands: [group, label]. A pending question from it outranks "running".
export function statusOf(t, asks) {
  const outcome = t.outcome ?? t.result?.outcome;
  const ask = asks.find((a) => a.task_id === t.id);
  if (ask && LIVE.has(t.status)) return ["wait", ask.kind === "clarification" ? "Needs your answer" : "Needs your OK"];
  if (LIVE.has(t.status)) return ["live", "Running"];
  if (t.status === "WAITING_DEVICE") return ["wait", "Waiting for your device"];
  if (outcome === "unconfirmed") return ["other", "Unconfirmed"];
  if (outcome === "failed") return ["failed", "Failed"];
  if (outcome === "partial") return ["failed", "Partly done"];
  if (t.status === "COMPLETED") return ["done", "Completed"];
  if (t.status === "FAILED") return ["failed", "Failed"];
  if (t.status.startsWith("PARTIAL")) return ["failed", "Partly done"];
  if (t.status === "CANCELLED") return ["other", "Stopped"];
  return ["other", t.status.toLowerCase().replaceAll("_", " ")];
}
export const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");

// Every recorded step of one request, fetched only when asked for.
function Steps({ id }) {
  const { data } = useApi(`/api/v1/tasks/${id}/events`);
  return (
    <ul className="timeline">
      {(data || []).map((e) => <li key={e.seq || e.id}><time>{fmtClock(e.ts)}</time><span>{e.type.replaceAll(".", " · ")}{e.data?.tool ? ` — ${e.data.tool}` : ""}{e.data?.ms != null ? ` (${e.data.ms} ms)` : ""}{e.data?.status ? ` ${String(e.data.status).toLowerCase()}` : ""}</span></li>)}
    </ul>
  );
}

function Timeline({ id }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide technical details" : "Show technical details"}</button>
      {open && <Steps id={id} />}
    </>
  );
}

function Detail({ id }) {
  const { data } = useApi(`/api/v1/tasks/${id}`, { every: 3000 });
  if (!data) return <p className="muted pad">Loading…</p>;
  const r = data.result || {};
  return (
    <div className="detail">
      {(data.agents || []).map((a) => (
        <div className={`mini ${a.status}`} key={a.id}><i /><div><b>{a.role} helper</b> · {a.title}<small>{a.error || (a.output && a.output.summary) || a.current_operation || ""}</small></div></div>
      ))}
      {r.details_markdown && r.details_markdown !== r.spoken && <p className="long">{r.details_markdown}</p>}
      {(data.artifacts || []).map((f) => <a className="chip" key={f.id || f.url} href={signed(f.url)} target="_blank" rel="noreferrer">{f.name || "file"}</a>)}
      {data.error && <p className="muted">{data.error}</p>}
      <Timeline id={id} />
    </div>
  );
}

const REPEAT = [["", "Once"], ["daily", "Every day"], ["weekdays", "Weekdays"], ["weekly", "Every week"]];
const pad = (n) => String(n).padStart(2, "0");
const localInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const soon = () => { const d = new Date(Date.now() + 60 * 60 * 1000); d.setMinutes(0, 0, 0); return localInput(d); };
function whenText(iso) {
  const d = new Date(iso);
  const day = d.toDateString() === new Date().toDateString() ? "Today" : d.toDateString() === new Date(Date.now() + 864e5).toDateString() ? "Tomorrow"
    : d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  return `${day}, ${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
}

// Reminders (Slipstream tells you) and scheduled tasks (Slipstream does it). Add here, or just say it to Slipstream.
export function Scheduled() {
  const { data, reload } = useApi("/api/v1/schedules", { every: 5000 });
  const [text, setText] = useState("");
  const [when, setWhen] = useState(soon);
  const [repeat, setRepeat] = useState("");
  const [doIt, setDoIt] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const add = async (e) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true); setErr("");
    try {
      await api("/api/v1/schedules", { method: "POST", body: JSON.stringify({
        title: doIt ? "" : text.trim(), instruction: doIt ? text.trim() : "", when_iso: when, repeat }) });
      setText(""); setWhen(soon()); setRepeat(""); setDoIt(false); setFormOpen(false); reload();
    } catch (e2) { setErr(e2.message || "Couldn't add that"); }
    setBusy(false);
  };
  const act = async (id, what) => { setErr(""); await api(`/api/v1/schedules/${id}/${what}`, { method: "POST" }).catch((e) => setErr(`That didn’t work: ${e.message}`)); reload(); };
  const rows = data || [];
  return (
    <section className="sched" aria-label="Scheduled">
      <div className="schedhead">
        <h2>Scheduled</h2>
        <button type="button" className="chip" onClick={() => setFormOpen(!formOpen)} aria-expanded={formOpen}>{formOpen ? "Close" : "+ Add"}</button>
      </div>
      {formOpen && <p className="muted">A reminder tells you. A task is done by Slipstream at the time. You can also just say it: “remind me at 6”.</p>}
      {formOpen && <form className="schedform" onSubmit={add}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={doIt ? "What should Slipstream do? e.g. read me the news" : "Remind me to… e.g. call Raj"} aria-label="What" />
        <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} aria-label="When" />
        <select value={repeat} onChange={(e) => setRepeat(e.target.value)} aria-label="Repeat">{REPEAT.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <label className="check"><input type="checkbox" checked={doIt} onChange={(e) => setDoIt(e.target.checked)} /> Slipstream does it</label>
        <button className="chip primary" disabled={busy || !text.trim()}>Add</button>
      </form>}
      {err && <p className="err" role="alert">{err}</p>}
      {rows.length === 0 ? (!formOpen && <p className="muted none">Nothing scheduled. Tap + Add, or say “remind me at 6”.</p>) : (
        <div className="list">
          {rows.map((r) => (
            <article key={r.id} className="task schedrow">
              <div className="schedmain">
                <strong>{clip(r.title, 90)}</strong>
                <small>{r.kind === "task" ? "Task" : "Reminder"} · {whenText(r.when)}{r.repeat ? ` · ${REPEAT.find(([v]) => v === r.repeat)?.[1]?.toLowerCase()}` : ""}{r.kind === "task" && r.instruction ? ` · ${clip(r.instruction, 70)}` : ""}</small>
              </div>
              <div className="schedact">
                <button className="chip" onClick={() => act(r.id, "run")}>{r.kind === "task" ? "Run now" : "Remind now"}</button>
                <button className="chip" onClick={() => act(r.id, "cancel")}>Cancel</button>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export default function Activity() {
  const { data, error, reload } = useApi("/api/v1/tasks?limit=40", { every: 4000 });
  const approvals = useApi("/api/v1/approvals?status=pending", { every: 4000 });
  const [filter, setFilter] = useState("all");
  const [open, setOpen] = useState(null);
  const [find, setFind] = useState("");
  const [stopError, setStopError] = useState("");
  const tasks = (data || []).filter((t) => t.source !== "system").map((t) => ({ ...t, state: statusOf(t, approvals.data || []) }))
    .filter((t) => filter === "all" || t.state[0] === filter)
    .filter((t) => `${t.instruction} ${t.spoken || ""}`.toLowerCase().includes(find.trim().toLowerCase()));
  const cancel = async (id) => {
    setStopError("");
    try { await api(`/api/v1/tasks/${id}/cancel`, { method: "POST" }); } catch (e) { setStopError(`Couldn’t stop it: ${e.message}`); }
    reload();
  };

  return (
    <Page title="Activity" sub="Everything Slipstream has done or is doing for you.">
      <Scheduled />
      <div className="filters">{FILTERS.map(([k, l]) => <button key={k} className={`chip ${filter === k ? "on" : ""}`} onClick={() => setFilter(k)}>{l}</button>)}</div>
      <input className="search" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search recent requests and answers" aria-label="Search activity" />
      {(error || stopError) && <p className="err" role="alert">{stopError || `Couldn’t load your activity: ${error}`}</p>}
      {!data && !error ? <p className="muted">Loading…</p> : tasks.length === 0 ? <Empty hint={find || filter !== "all" ? "Try another filter or search." : "Ask for something on the Talk screen."}>{find || filter !== "all" ? "Nothing matches." : "Nothing here yet."}</Empty> : (
        <div className="list">
          {tasks.map((t) => (
            <article key={t.id} className={`task ${t.status}`}>
              <button className="head" onClick={() => setOpen(open === t.id ? null : t.id)} aria-expanded={open === t.id}>
                <i className={`dot ${t.state[0]}`} aria-hidden="true" />
                <div><strong>{clip(t.instruction, 90)}</strong><em className={`state ${t.state[0]}`}>{t.state[1]}</em>{t.spoken && <small>{clip(t.spoken, 120)}</small>}</div>
                <time>{ago(t.created_at)}</time>
              </button>
              {LIVE.has(t.status) && <button className="link stop" onClick={() => cancel(t.id)}>Stop</button>}
              {open === t.id && <Detail id={t.id} />}
            </article>
          ))}
        </div>
      )}
    </Page>
  );
}
