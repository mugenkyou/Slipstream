import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BASE, api } from "./api.js";

// Poll an API path; refresh on demand. Returns {data, error, reload}.
export function useApi(path, { every = 0, initial = null } = {}) {
  const [data, setData] = useState(initial);
  const [error, setError] = useState(null);
  const alive = useRef(true);
  const reload = useCallback(async () => {
    try {
      const d = await api(path);
      if (alive.current) { setData(d); setError(null); }
    } catch (e) {
      if (alive.current) setError(e.message || String(e));
    }
  }, [path]);
  useEffect(() => {
    alive.current = true;
    reload();
    const i = every ? setInterval(reload, every) : null;
    return () => { alive.current = false; if (i) clearInterval(i); };
  }, [reload, every]);
  return { data, error, reload };
}

export const Page = ({ title, sub, action, children }) => (
  <section className="page">
    <header className="page-head">
      <div><h1>{title}</h1>{sub && <p className="sub">{sub}</p>}</div>
      {action}
    </header>
    {children}
  </section>
);

export const Card = ({ title, aside, children, tone }) => (
  <section className={`panel ${tone || ""}`}>
    {(title || aside) && <header><h2>{title}</h2>{aside}</header>}
    {children}
  </section>
);

export const Choice = ({ name, value, options, onPick }) => (
  <div className="setting">
    <span>{name}</span>
    <div className="seg" role="radiogroup" aria-label={name}>
      {options.map(([v, l], i) => <button key={v} type="button" role="radio" aria-checked={value === v} className={value === v ? "on" : ""} onClick={() => onPick(v)}
        tabIndex={value === v || (i === 0 && !options.some(([x]) => x === value)) ? 0 : -1}
        onKeyDown={(e) => {
          const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
          if (!step) return;
          e.preventDefault();
          const to = (i + step + options.length) % options.length;
          e.currentTarget.parentNode.children[to].focus();
          onPick(options[to][0]);
        }}>{l}</button>)}
    </div>
  </div>
);

export const Status = ({ tone = "", children }) => <span className={`keypill ${tone}`}>{children}</span>;

export const Empty = ({ children, hint }) => (
  <div className="empty"><p>{children}</p>{hint && <small>{hint}</small>}</div>
);

const IST = { timeZone: "Asia/Kolkata" };
export const fmtTime = (ts) => new Date(ts * 1000).toLocaleTimeString("en-IN", { ...IST, hour: "numeric", minute: "2-digit" });
export const fmtClock = (ts) => new Date(ts * 1000).toLocaleTimeString("en-IN", { ...IST, hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const dayKey = (ts) => new Date(ts * 1000).toLocaleDateString("en-CA", IST);
export function dayLabel(ts) {
  const today = dayKey(Date.now() / 1000), tomorrow = dayKey(Date.now() / 1000 + 86400), k = dayKey(ts);
  if (k === today) return "Today";
  if (k === tomorrow) return "Tomorrow";
  return new Date(ts * 1000).toLocaleDateString("en-IN", { ...IST, weekday: "long", day: "numeric", month: "short" });
}
export function ago(ts) {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString("en-IN", { ...IST, day: "numeric", month: "short" });
}
export function until(ts) {
  const m = Math.round((ts - Date.now() / 1000) / 60);
  if (m <= 0) return "now";
  if (m < 60) return `in ${m} min`;
  if (m < 1440) return `in ${Math.round(m / 60)} h`;
  return `in ${Math.round(m / 1440)} d`;
}

export const REPO = "https://github.com/mugenkyou/Slipstream";

// The one mascot (docs/brand): only its mood changes. Served by the backend with the bar's artwork.
export function Mascot({ state = "idle", size = 96 }) {
  return <img className="mascot" src={`${BASE}/brand/avatar-${state}-transparent.svg`} width={size} height={size} alt={`Slipstream, ${state}`} />;
}

// Native modal <dialog>: keyboard focus stays inside and the page behind cannot be used. Put on <body>, so it shows even
// when the page that raised it is hidden. Focus starts on a text box if there is one, never on a button that agrees to something.
export function Modal({ children, className = "", label, role, onCancel }) {
  const ref = useRef(null);
  useEffect(() => {
    const d = ref.current;
    d.showModal();
    (d.querySelector("input:not([type=checkbox], [type=radio])") || d).focus();
    return () => d.close();
  }, []);
  return createPortal(
    <dialog ref={ref} tabIndex={-1} className={className} role={role} aria-label={label} onCancel={(e) => e.preventDefault()}
      // Esc is taken at the key: a browser closes the dialog on a second Esc even when "cancel" was refused.
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onCancel?.(); } }}>{children}</dialog>,
    document.body,
  );
}
