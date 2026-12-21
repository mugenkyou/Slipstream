import { useEffect, useState } from "react";
import { useActivity } from "./activity.js";
import { TOKEN } from "./api.js";

const TERMINAL = new Set(["COMPLETED", "FAILED", "SKIPPED", "CANCELLED"]);
const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s || "");

// Neutral marks for things that aren't a brand (our own memory, the web, the phone, the laptop, the agent team).
const GENERIC = {
  slipstream: <><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="3" /></>,
  web: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" /></>,
  phone: <><rect x="7" y="2.5" width="10" height="19" rx="2.5" /><path d="M11 18.5h2" /></>,
  laptop: <><rect x="4" y="5" width="16" height="11" rx="1.5" /><path d="M2.5 19h19" /></>,
  agents: <><circle cx="8" cy="9" r="3" /><circle cx="16.5" cy="9" r="2.5" /><path d="M3 19c.5-3 2.5-4.5 5-4.5s4.5 1.5 5 4.5M14 14.7c.8-.3 1.6-.4 2.5-.4 2 0 3.5 1.2 4 3.7" /></>,
  messages: <><path d="M4 6h16v10H9l-5 4z" /></>,
};

export function Logo({ brand, src, size = 16 }) {
  const root = import.meta.env.BASE_URL.replace(/app2\/$/, "");
  const url = src ? `${root}${src.replace(/^\//, "")}${TOKEN && src.startsWith("/api/") ? (src.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(TOKEN) : ""}` : null;
  if (url) return <img className="logo" src={url} alt="" width={size} height={size} draggable={false} />;
  return (
    <svg className="logo generic" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {GENERIC[brand] || GENERIC.line}
    </svg>
  );
}

// A light in the service's own color: blinks while the step runs, solid when done, hollow when it failed.
function Light({ color, status }) {
  return <i className={`light ${status}`} style={{ "--brand": color || "#0a0a0a" }} aria-hidden />;
}

const norm = (item, kind) => kind === "step"
  ? { key: `s${item.id}`, kind, brand: item.brand, color: item.color, logo: item.logo, sources: item.sources || [], label: item.label, detail: item.ms != null ? `${item.ms >= 1000 ? (item.ms / 1000).toFixed(1) + " s" : item.ms + " ms"}` : "",
      status: item.status === "ok" ? "done" : item.status }
  : { key: `a${item.id}`, kind, brand: item.brand, color: item.color, logo: item.logo, label: `${item.role_label} agent`, sub: clip(item.error || item.summary || item.operation || item.title, 110),
      status: item.unconfirmed ? "unconfirmed" : item.status === "CANCELLED" ? "stopped" : !TERMINAL.has(item.status) ? (item.status === "QUEUED" ? "queued" : "running") : item.status === "COMPLETED" ? "done" : "failed",
      detail: item.status === "WAITING" ? "waiting for you" : "" };

// What Slipstream is doing, for EVERY request: tool steps and team agents with logos and brand-colored lights.
export function Progress({ thinking = false }) {
  const feed = useActivity();
  const [open, setOpen] = useState(false);
  const rows = [...feed.steps.map((s) => norm(s, "step")), ...feed.agents.map((a) => norm(a, "agent"))];
  const running = rows.filter((r) => r.status === "running");
  const first = feed.steps[0]?.ts;
  useEffect(() => { if (!rows.length) setOpen(false); }, [rows.length]);   // fold away when a new request starts
  if (!rows.length && !thinking && !(feed.handoffs || []).length) return null;

  const now = running[running.length - 1] || rows.filter((r) => r.status === "queued")[0];
  const done = rows.filter((r) => r.status === "done").length;
  const failed = rows.filter((r) => r.status === "failed").length;
  const total = feed.steps.length ? Math.max(0, Math.max(...feed.steps.map((s) => s.ts + (s.ms || 0) / 1000)) - first) : 0;   // first start to last finish
  const unresolved = rows.some(r => r.status === "unconfirmed");
  const stopped = rows.some(r => r.status === "stopped");
  const headline = now ? now.label : thinking ? "Thinking" : stopped ? "Stopped" : unresolved ? "Result unconfirmed" :
    failed ? `${done} done · ${failed} didn’t work` : `Done · ${rows.length} step${rows.length === 1 ? "" : "s"}`;
  const lead = now || rows.at(-1);
  const brand = lead?.brand || "slipstream";
  const status = now || thinking ? "running" : stopped ? "stopped" : unresolved ? "unconfirmed" : failed ? "failed" : "done";

  return (
    <section className={`progress ${now || thinking ? "live" : "settled"}`} aria-live="polite">
      <button className="summary" onClick={() => setOpen(!open)} aria-expanded={open} disabled={!rows.length}>
        <Light color={lead?.color} status={status} />
        <Logo brand={brand} src={lead?.logo} />
        <span className="headline">{headline}{now?.sub ? <small> · {now.sub}</small> : null}</span>
        <span className="dots" aria-hidden>{rows.map((r) => <Light key={r.key} color={r.color} status={r.status} />)}</span>
        {!!rows.length && <svg className={open ? "chev open" : "chev"} width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="m6 9 6 6 6-6" /></svg>}
      </button>
      {(feed.handoffs || []).length > 0 && (
        <div className="handoffs">
          {feed.handoffs.map((h, i) => (
            <a key={i} className="chip primary" href={h.link} target="_blank" rel="noreferrer">Open {h.label}{h.recipient ? ` · ${h.recipient}` : ""} and send</a>
          ))}
        </div>
      )}
      {open && (
        <ol className="steps">
          {rows.map((r) => (
            <li key={r.key} className={r.status}>
              <Light color={r.color} status={r.status} />
              <Logo brand={r.brand} src={r.logo} />
              <div><strong>{r.label}</strong>
                {r.sources?.length ? <span className="sources" title={r.sources.map((s) => s.domain).join(", ")}>{r.sources.map((s) => <Logo key={s.domain} brand={s.brand} src={s.logo} size={14} />)}</span> : null}
                {r.sub ? <p>{r.sub}</p> : null}</div>
              <em>{r.status === "queued" ? "waiting" : ["unconfirmed", "stopped"].includes(r.status) ? r.status : r.detail}</em>
            </li>
          ))}
          {total > 0 && !now && <li className="total"><span>Took {total.toFixed(1)} s</span></li>}
        </ol>
      )}
    </section>
  );
}
