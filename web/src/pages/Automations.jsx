import { useApi, Card, Empty, Page, Status, ago } from "../ui.jsx";
import { LIVE, Scheduled, clip, statusOf } from "./Activity.jsx";

const RESULT = (r) => (r.ok === false ? ["bad", "Failed"] : r.kind === "reminder" ? ["on", "Reminded"] : r.ok ? ["on", "Completed"] : ["", "Ran"]);

// What runs by itself: what is working or waiting now, what is planned, and every time something went off.
export default function Automations({ go }) {
  const tasks = useApi("/api/v1/tasks?limit=40", { every: 4000 });
  const asks = useApi("/api/v1/approvals?status=pending", { every: 4000 });
  const history = useApi("/api/v1/schedules/history", { every: 10000 });
  const pending = asks.data || [];
  const now = (tasks.data || []).filter((t) => t.source !== "system" && (LIVE.has(t.status) || t.status === "WAITING_DEVICE"));
  const failed = tasks.error || asks.error || history.error;
  return (
    <Page title="Automations" sub="Reminders and tasks that run by themselves, and what happened.">
      {failed && <p className="err" role="alert">Couldn’t load everything: {failed}</p>}
      <Card title="Now" aside={pending.length > 0 && <Status tone="bad">{pending.length} waiting for your OK</Status>}>
        {tasks.data && now.length === 0 && pending.length === 0 && <p className="muted">Nothing is running or waiting.</p>}
        {pending.map((a) => <div className="devrow" key={a.id}><div>{a.title}<small>{a.target || "Answer the card on your screen"}</small></div><Status tone="bad">{a.kind === "clarification" ? "Needs your answer" : "Needs your OK"}</Status></div>)}
        {now.map((t) => { const [group, label] = statusOf(t, pending); return (
          <div className="devrow" key={t.id}><div>{clip(t.instruction, 90)}<small>started {ago(t.created_at)}</small></div><Status tone={group === "live" ? "on" : ""}>{label}</Status></div>); })}
      </Card>
      <Scheduled />
      <Card title="History" aside={<button type="button" className="link" onClick={() => go("activity")}>All activity</button>}>
        {!history.data && !history.error && <p className="muted">Loading…</p>}
        {history.data?.length === 0 && <Empty hint="Reminders and scheduled tasks show up here after they go off.">Nothing has run yet.</Empty>}
        {(history.data || []).map((r) => { const [tone, label] = RESULT(r); return (
          <div className="devrow" key={r.seq}><div>{clip(r.title, 90)}<small>{ago(r.ts)}{r.late ? " · was late: Slipstream was closed at the time" : ""}{r.result ? ` · ${clip(r.result, 140)}` : ""}</small></div><Status tone={tone}>{label}</Status></div>); })}
      </Card>
    </Page>
  );
}
