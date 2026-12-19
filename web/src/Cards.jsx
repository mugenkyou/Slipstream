import { useEffect, useState } from "react";
import { api } from "./api.js";
import { useActivity } from "./activity.js";
import { Logo } from "./Steps.jsx";

export { Progress } from "./Steps.jsx";

const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s || "");

// Every pending approval, from the shared live feed (plus any the page already knows): a question raised in the middle
// of a run reaches the screen immediately. De-duplicated by id.
export function usePendingApprovals(extra = []) {
  const feed = useActivity();
  const seen = new Set();
  return [...(feed.approvals || []), ...extra].filter((a) => (seen.has(a.id) ? false : seen.add(a.id)));
}

// The one thing that needs the user: shown prominently, everything else steps back (see .convo.blocked).
export function ApprovalCards({ state }) {
  const list = usePendingApprovals(state?.approvals || []);
  const [busy, setBusy] = useState(null);
  const [text, setText] = useState({});
  if (!list.length) return null;
  const decide = async (a, approved, choice) => {
    setBusy(a.id);
    try {
      await api(`/api/v1/approvals/${a.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ approved, choice: choice || null, payload: text[a.id] ? { value: text[a.id] } : null }),
      });
    } finally { setBusy(null); }
  };
  const a = list[0];       // one decision at a time
  const p = a.payload || {};
  const options = a.options || [];
  const money = a.risk === "high" && /trade|pay|order|money|transfer/i.test(a.action_type || "");   // "real money" only for payments and trades
  return (
    <div className="modal-scrim">
    <section className={`ask modal ${money ? "money" : ""}`} role="alertdialog" aria-modal="true" aria-label={a.title}>
      <div className="eyebrow">
        {a.logo ? <Logo brand={a.brand} src={a.logo} size={14} /> : null}
        {a.kind === "clarification" ? "Quick question" : money ? "Needs your OK · real money" : "Needs your OK"}{list.length > 1 ? ` · 1 of ${list.length}` : ""}
      </div>
      <h3>{a.title}</h3>
      {a.target && <p className="muted">{a.target}</p>}
      {p.subject && <p className="subject">{p.subject}</p>}
      {p.message && !options.length && <pre>{p.message}</pre>}
      {a.kind === "clarification" && !options.length && (
        <input autoFocus placeholder={p.placeholder || "Type your answer"} value={text[a.id] || ""} onChange={(e) => setText({ ...text, [a.id]: e.target.value })}
          onKeyDown={(e) => e.key === "Enter" && decide(a, true)} />
      )}
      {options.length ? (
        // Choices are horizontal bars, one per line: the title on top, the detail (channel, length) underneath, and the
        // catch-all ("Show all results", "Something else") lighter at the end. Never a row of cramped columns.
        <div className="bars" role="group" aria-label="Choices">
          {options.map((o) => {
            const [title, detail] = String(o.label).split(" · ");
            const other = ["search", "other"].includes(o.id);
            return (
              <button key={o.id} type="button" className={`bar ${other ? "other" : ""}`} disabled={busy === a.id} onClick={() => decide(a, true, o.id)}>
                <b>{title}</b>{detail && <small>{detail}</small>}
              </button>
            );
          })}
          <button type="button" className="barskip" disabled={busy === a.id} onClick={() => decide(a, false)}>Not now</button>
        </div>
      ) : (
        <div className="row">
          <button className="primary" disabled={busy === a.id} onClick={() => decide(a, true)}>{a.kind === "clarification" ? "Send answer" : money ? "Yes, do it" : "Approve"}</button>
          <button disabled={busy === a.id} onClick={() => decide(a, false)}>{a.kind === "clarification" ? "Skip" : money ? "No, cancel" : "Decline"}</button>
        </div>
      )}
      {/* the card covers the page, so Stop has to be reachable from inside it */}
      <button type="button" className="stop-all" onClick={() => api("/api/v1/stop", { method: "POST" }).catch((e) => window.alert(`Couldn't stop: ${e.message}`))}>
        ■ Stop everything
      </button>
    </section>
    </div>
  );
}

// Suggestions come from the user's own data, not a fixed list: what's pending, what's due.
export function useSuggestions() {
  const [list, setList] = useState(["What do you know about me?"]);
  useEffect(() => {
    let off = false;
    (async () => {
      const out = [];
      try {
        const p = await api("/api/v1/knowledge/pending");
        if (p.pending?.length) out.push(p.pending.length === 1 ? `Do: ${clip(p.pending[0].title, 40)}` : `Do my ${p.pending.length} pending tasks`);
      } catch { /* offline */ }
      try {
        const a = await api("/api/v1/memory/attention?days=7");
        if (a.due?.length) out.push("What's due this week?");
      } catch { /* offline */ }
      out.push("What do you know about me?");
      if (!off) setList([...new Set(out)].slice(0, 3));
    })();
    return () => { off = true; };
  }, []);
  return list;
}
