import { useState } from "react";
import { api } from "../api.js";
import { MemoryUpdates } from "../Providers.jsx";
import { Card, Empty, Page, ago, useApi } from "../ui.jsx";

const AREAS = [["family", "Family"], ["health", "Health"], ["money", "Money"], ["work", "Work"], ["personal", "Personal"]];
function Ask() {
  const [q, setQ] = useState("");
  const [out, setOut] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    try { setOut(await api("/api/v1/memory/ask", { method: "POST", body: JSON.stringify({ question: q }) })); }
    catch (err) { setOut({ answer: err.message, sources: [] }); }
    finally { setBusy(false); }
  };
  return (
    <div>
      <form className="askbox" onSubmit={submit}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask your memory — “Rent entha Raj uncle ki?”" aria-label="Ask your memory" />
        <button className="chip primary" disabled={busy || !q.trim()}>{busy ? "…" : "Ask"}</button>
      </form>
      {out && (
        <section className="answer">
          <p>{out.answer}</p>
          {out.abstained && <small>I didn’t guess: nothing I know says this.</small>}
          {(out.sources || []).map((s) => <div className="source" key={s.n}><span>{s.n}</span><div><small>{s.source}</small>{s.content}</div></div>)}
        </section>
      )}
    </div>
  );
}

function Priorities({ model, reload }) {
  const set = async (k, v) => { await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ priorities: { [k]: v } }) }); reload(); };
  return AREAS.map(([k, label]) => (
    <div className="prio" key={k}>
      <span>{label}</span>
      <div role="radiogroup" aria-label={label}>
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} role="radio" aria-checked={(model.priorities?.[k] || 3) === n} className={(model.priorities?.[k] || 3) >= n ? "on" : ""} onClick={() => set(k, n)} aria-label={`${label} ${n}`} />
        ))}
      </div>
    </div>
  ));
}

function Chips({ title, field, values, reload }) {
  const [v, setV] = useState("");
  const add = async (e) => { e.preventDefault(); if (!v.trim()) return; await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ [field]: [v.trim()] }) }); setV(""); reload(); };
  return (
    <div className="chiprow">
      <h3>{title}</h3>
      <div>{(values || []).map((x) => <span className="tag" key={x}>{x}</span>)}
        <form onSubmit={add}><input value={v} onChange={(e) => setV(e.target.value)} placeholder="Add…" aria-label={`Add ${title}`} /></form></div>
    </div>
  );
}

// One fact: where it came from, when, and what you can do to it. Removing asks twice (no browser dialog).
function Fact({ m, reload }) {
  const [edit, setEdit] = useState(null);
  const [sure, setSure] = useState(false);
  const [error, setError] = useState("");
  const call = async (path, opt) => {
    setError("");
    try { await api(path, opt); setEdit(null); reload(); } catch (e) { setError(e.message); }
  };
  return (
    <div className="row fact">
      <time className="muted when">{ago(m.occurred_at || m.created_at)}</time>
      <div className="grow">
        {edit == null ? <span className={m.invalid_at ? "old" : ""}>{m.content}</span> : (
          <form className="inline" onSubmit={(e) => { e.preventDefault(); if (edit.trim()) call(`/api/v1/memory/${m.id}`, { method: "PUT", body: JSON.stringify({ content: edit.trim() }) }); }}>
            <input autoFocus value={edit} onChange={(e) => setEdit(e.target.value)} aria-label="Correct this fact" />
            <button className="chip primary">Save</button>
          </form>
        )}
        <small>{m.source}{m.invalid_at ? " · replaced by a newer fact" : ""}{m.status === "proposed" ? " · awaiting your OK" : ""}</small>
        {error && <small className="err">{error}</small>}
      </div>
      <div className="factact">
        {m.status === "proposed" ? <>
          <button className="link" onClick={() => call(`/api/v1/memory/${m.id}/confirm`, { method: "POST" })}>Remember</button>
          <button className="link" onClick={() => call(`/api/v1/memory/${m.id}/reject`, { method: "POST" })}>No</button>
        </> : !m.invalid_at && <button className="link" onClick={() => setEdit(edit == null ? m.content : null)}>{edit == null ? "Correct" : "Cancel"}</button>}
        <button className="link" onBlur={() => setSure(false)} onClick={() => (sure ? call(`/api/v1/memory/${m.id}`, { method: "DELETE" }) : setSure(true))}>{sure ? "Really remove?" : "Remove"}</button>
      </div>
    </div>
  );
}

export default function Memory() {
  const um = useApi("/api/v1/knowledge/user-model");
  const mem = useApi("/api/v1/memory/timeline?limit=200&skip_calendar=true", { every: 30000 });
  const [history, setHistory] = useState(false);
  const [find, setFind] = useState("");
  const model = um.data?.model;
  const needle = find.trim().toLowerCase();
  const facts = (mem.data || []).filter((m) => m.status !== "quarantined" && m.category !== "calendar" && (history || !m.invalid_at)
    && (!needle || `${m.content} ${m.source}`.toLowerCase().includes(needle)));

  return (
    <Page title="Memory" sub="What Slipstream remembers about you, so you don’t have to repeat yourself. You can correct or remove anything.">
      <Ask />
      <Card title={`Facts · ${facts.length}`} aside={<button className="link" onClick={() => setHistory(!history)}>{history ? "Hide old versions" : "Show old versions"}</button>}>
        <input className="search" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Filter facts by word or source" aria-label="Filter facts" />
        {mem.error && <p className="err">{mem.error}</p>}
        {facts.length === 0 ? <Empty hint="Facts are learned from your messages, calls, calendar and our conversations.">{needle ? "No fact matches that." : "Nothing learned yet."}</Empty> :
          facts.map((m) => <Fact key={m.id} m={m} reload={mem.reload} />)}
      </Card>
      {model && (
        <Card title="What matters to you">
          <p className="muted">Slipstream puts your to-dos in order using this. Tap a bar: 1 matters least, 5 most.</p>
          <Priorities model={model} reload={um.reload} />
          <Chips title="Routines" field="routines" values={model.routines} reload={um.reload} />
          <Chips title="Rules for me" field="constraints" values={model.constraints} reload={um.reload} />
        </Card>
      )}
      <MemoryUpdates onDone={() => mem.reload()} />
    </Page>
  );
}
