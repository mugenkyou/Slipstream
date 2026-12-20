import { useState } from "react";
import { Card, Empty, Page, useApi } from "../ui.jsx";

const SERIES = [["completed", "Completed"], ["failed", "Failed or partial"], ["other", "Other (running, waiting, cancelled)"]];
const secs = (ms) => (ms == null ? "—" : ms < 1000 ? `${ms} ms` : ms < 90000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 60000)} min`);
const label = (iso) => new Date(iso + "T00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });

const Stat = ({ name, value, note }) => <div className="tile"><span>{name}</span><b>{value}</b>{note && <small>{note}</small>}</div>;

// Requests per day, stacked. 2 px gaps between segments; hover or focus a day for its numbers.
function Daily({ rows }) {
  const [at, setAt] = useState(null);
  const max = Math.max(4, ...rows.map((r) => r.completed + r.failed + r.other));
  const W = 800, H = 180, left = 30, step = (W - left) / rows.length, bar = Math.max(2, Math.min(26, step * 0.7));
  const y = (n) => (n / max) * (H - 10);
  const tip = at != null && rows[at];
  return (
    <div>
      <div className="legend">{SERIES.map(([k, l]) => <span key={k}><i className={k} />{l}</span>)}</div>
      <svg className="chart" viewBox={`0 0 ${W} ${H + 24}`} role="img" aria-label="Requests per day" onMouseLeave={() => setAt(null)}>
        {[0, 0.5, 1].map((f) => <g key={f}><line x1={left} x2={W} y1={H - y(max * f)} y2={H - y(max * f)} /><text x={left - 6} y={H - y(max * f) + 4} textAnchor="end">{Math.round(max * f)}</text></g>)}
        {rows.map((r, i) => {
          let top = H;
          const x = left + i * step + (step - bar) / 2;
          return (
            <g key={r.date} tabIndex={0} onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} className={at === i ? "hot" : ""} aria-label={`${label(r.date)}: ${r.completed} completed, ${r.failed} failed, ${r.other} other`}>
              <rect className="hit" x={left + i * step} y="0" width={step} height={H} />
              {SERIES.map(([k]) => {
                if (!r[k]) return null;
                const h = y(r[k]);
                top -= h;
                return <rect key={k} className={k} x={x} y={top} width={bar} height={Math.max(1, h - 2)} rx={Math.min(3, bar / 2)} />;
              })}
            </g>
          );
        })}
        <text x={left} y={H + 18}>{label(rows[0].date)}</text>
        <text x={W} y={H + 18} textAnchor="end">{label(rows[rows.length - 1].date)}</text>
      </svg>
      <p className="muted" role="status">{tip ? `${label(tip.date)}: ${tip.completed} completed, ${tip.failed} failed, ${tip.other} other` : "Point at a day for its numbers."}</p>
      <details>
        <summary className="link">Show as a table</summary>
        <table className="table">
          <thead><tr><th>Day</th><th>Completed</th><th>Failed</th><th>Other</th></tr></thead>
          <tbody>{rows.filter((r) => r.completed + r.failed + r.other).map((r) => <tr key={r.date}><td>{label(r.date)}</td><td>{r.completed}</td><td>{r.failed}</td><td>{r.other}</td></tr>)}</tbody>
        </table>
      </details>
    </div>
  );
}

function Bars({ rows, unit }) {
  const max = Math.max(1, ...rows.map((r) => r.runs));
  return rows.map((r) => (
    <div className="hbar" key={r.name} title={`${r.name}: ${r.runs} ${unit}, ${r.failed} failed, average ${secs(r.avg_ms)}`}>
      <span>{r.name.replaceAll("_", " ")}</span>
      <div><i style={{ width: `${(r.runs / max) * 100}%` }} /></div>
      <small>{r.runs}{r.failed ? ` · ${r.failed} failed` : ""} · {secs(r.avg_ms)}</small>
    </div>
  ));
}

function Health() {
  const health = useApi("/health", { every: 15000 });
  const load = useApi("/api/v1/agents/load", { every: 5000 });
  const devices = useApi("/api/v1/devices", { every: 15000 });
  const h = health.data;
  const list = Object.entries(devices.data?.devices || {});
  const rows = [
    ["Slipstream", !health.error && h?.ok, health.error ? "not answering" : "running"],
    ["AI service", h?.llm?.length > 0, h?.llm?.join(", ") || "none connected"],
    ["Voice", h?.voice, h?.voice ? "ready" : "no speech provider"],
    ["Web browsing", Boolean(h?.browser_mode), h?.browser_mode === "local" ? "on this computer" : h?.browser_mode || "unknown"],
    ...list.map(([id, d]) => [d.name || id, d.online, d.online ? "connected" : "offline"]),
    ["Helpers working", true, load.data ? `${load.data.active} of ${load.data.max}` : "—"],
  ];
  return (
    <Card title="Is everything working?">
      {rows.map(([name, ok, text], i) => <div className="health" key={i}><i className={ok ? "up" : ""} /><span>{name}</span><small>{text}</small></div>)}
    </Card>
  );
}

export default function Insights() {
  const [days, setDays] = useState(30);
  const { data, error } = useApi(`/api/v1/insights?days=${days}`, { every: 30000 });
  const t = data?.totals;
  return (
    <Page title="Insights" sub="How much Slipstream has done for you, counted from its own records. Costs are not recorded, so none are shown."
      action={<div className="filters" role="radiogroup" aria-label="Time range">{[7, 30, 90].map((d) => <button key={d} role="radio" aria-checked={days === d} className={`chip ${days === d ? "on" : ""}`} onClick={() => setDays(d)}>{d} days</button>)}</div>}>
      {error && <p className="err">{error}</p>}
      {data && data.days === days && <>
        <div className="tiles">
          <Stat name="Requests" value={t.total} />
          <Stat name="Completed" value={t.completed} />
          <Stat name="Failed or partial" value={t.failed} />
          <Stat name="Success rate" value={data.success_rate == null ? "—" : `${Math.round(data.success_rate * 100)}%`} note="of finished requests" />
          <Stat name="Average time" value={secs(data.avg_ms)} note="completed requests" />
        </div>
        <Card title="Requests per day">{t.total ? <Daily rows={data.daily} /> : <Empty hint="Ask for something on the Talk screen.">No requests in this period.</Empty>}</Card>
        <details className="more">
          <summary>Technical breakdown (tools, helpers and AI services)</summary>
        <Card title="Most-used tools" aside={<small className="muted">runs · failures · average time</small>}>{data.tools.length ? <Bars rows={data.tools} unit="runs" /> : <Empty>No tool has run in this period.</Empty>}</Card>
        <div className="cols">
          <Card title="Helpers (agents)">{data.agents.length ? <Bars rows={data.agents} unit="runs" /> : <Empty>No role agent has run in this period.</Empty>}</Card>
          <Card title="AI service use">{data.providers.length ? <Bars rows={data.providers} unit="steps" /> : <Empty>No model calls in this period.</Empty>}</Card>
        </div>
        </details>
      </>}
      <Health />
    </Page>
  );
}
