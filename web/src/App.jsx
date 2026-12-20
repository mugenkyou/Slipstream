import { useEffect, useState } from "react";
import { BASE, NATIVE, api, headers } from "./api.js";
import { stopSpeaking } from "./voice.js";
import Talk from "./pages/Talk.jsx";
import Today from "./pages/Today.jsx";
import Activity from "./pages/Activity.jsx";
import Insights from "./pages/Insights.jsx";
import Memory from "./pages/Memory.jsx";
import Profile from "./pages/Profile.jsx";
import Settings from "./pages/Settings.jsx";
import Trace from "./pages/Trace.jsx";
import Evals from "./pages/Evals.jsx";
import Onboarding from "./Onboarding.jsx";
import { Onboarding as DesktopSetup, useDesktop } from "./Desktop.jsx";
import { ProfileRow } from "./AboutYou.jsx";
import { resolved, savePrefs, usePrefs } from "./theme.js";
import { REPO } from "./ui.jsx";

const icon = (d) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
const ICONS = {
  talk: "M4 5h16v11H9l-5 4z", today: "M5 6h14v14H5zM5 10h14M9 3v4M15 3v4", activity: "M3 12h4l3-7 4 14 3-7h4",
  insights: "M5 20v-7M12 20V5M19 20v-10M3 20h18", memory: "M12 4c4 0 7 1 7 3s-3 3-7 3-7-1-7-3 3-3 7-3zM5 7v10c0 2 3 3 7 3s7-1 7-3V7M5 12c0 2 3 3 7 3s7-1 7-3",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4", trace: "M5 5h6v5H5zM13 14h6v5h-6zM8 10v6h5", evals: "M5 12l4 4 10-10",
};
const GITHUB = <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z" /></svg>;
// wide: desktop sidebar only (the phone's bottom bar has room for five)
const MAIN = [["talk", "Talk"], ["today", "Today"], ["activity", "Activity"], ["insights", "Insights", "wide"], ["memory", "Memory"]];
const PAGES = { today: Today, activity: Activity, insights: Insights, memory: Memory, profile: Profile, settings: Settings, trace: Trace, evals: Evals };
const DEV_ONLY = new Set(["trace", "evals"]);       // developer pages: shown on the PC, hidden in the phone app / on small screens
const isPhone = () => Boolean(NATIVE) || matchMedia("(max-width: 760px)").matches;
const parse = () => {
  const [view, sub] = location.hash.slice(1).replace(/^you$/, "settings/ai").split("/");     // old links: the installer opens #you for the keys
  const known = view === "talk" || Object.hasOwn(PAGES, view);
  return known && !(isPhone() && DEV_ONLY.has(view)) ? [view, sub || ""] : ["talk", ""];
};

export default function App() {
  const [[view, sub], setRoute] = useState(parse);
  const [phone, setPhone] = useState(isPhone);
  const [prefs] = usePrefs();
  const dark = resolved(prefs.theme) === "dark";
  const go = (to) => {
    history.replaceState(null, "", to === "talk" ? location.pathname + location.search : `#${to}`);
    const [v, s] = to.split("/");
    setRoute([v, s || ""]);
  };
  const [desktop] = useDesktop();
  const [setup, setSetup] = useState(false);
  useEffect(() => {
    const open = () => setSetup(true);
    window.addEventListener("slipstream:setup", open);
    return () => window.removeEventListener("slipstream:setup", open);
  }, []);
  useEffect(() => {
    const profile = () => go("profile"), hash = () => setRoute(parse());
    window.addEventListener("slipstream:open-profile", profile);
    window.addEventListener("hashchange", hash);
    const m = matchMedia("(max-width: 760px)"), on = () => setPhone(isPhone());
    m.addEventListener("change", on);
    return () => { window.removeEventListener("slipstream:open-profile", profile); window.removeEventListener("hashchange", hash); m.removeEventListener("change", on); };
  }, []);
  const Page = PAGES[view];
  const nav = ([v, l, cls = ""]) => (
    <button key={v} className={`nav ${cls} ${view === v ? "on" : ""}`} aria-current={view === v ? "page" : undefined} onClick={() => go(v)}>{icon(ICONS[v])}<span>{l}</span></button>
  );

  const [locked, setLocked] = useState(false);
  useEffect(() => { fetch(`${BASE}/api/v1/config`, { headers: headers() }).then((r) => setLocked(r.status === 401)).catch(() => {}); }, []);
  if (locked) return (
    <main className="scroll"><section className="page"><h1>Sign in to Slipstream</h1>
      <p className="sub">This browser does not have the access code yet. Open Slipstream from its desktop icon, scan the code in Settings &gt; Desktop and devices with your phone, or run <code>python -m app.authkey</code> in the backend folder.</p>
    </section></main>
  );

  return (
    <div className="app">
      <nav className="side">
        <div className="brand"><img src={`${import.meta.env.BASE_URL}brand/slipstream-horizontal${dark ? "-dark" : ""}.svg`} alt="Slipstream" width="138" /></div>
        {MAIN.map(nav)}
        {!phone && <><h6>Developer tools</h6>{nav(["trace", "Trace"])}{nav(["evals", "Evals"])}</>}
        <button className="nav stop-all" title="Stop everything Slipstream is doing"
          onClick={() => { stopSpeaking(); api("/api/v1/stop", { method: "POST" }).catch((e) => window.alert(`Couldn't stop: ${e.message}`)); }}>
          {icon("M7 7h10v10H7z")}<span>Stop</span>
        </button>
        {phone && nav(["settings", "Settings"])}
        <div className="foot">
          <ProfileRow on={view === "profile"} />
          {nav(["settings", "Settings"])}
          <div className="gh">
            <a className="star" href={REPO} target="_blank" rel="noreferrer">{GITHUB}<span>Star on GitHub</span><b aria-hidden="true">★</b></a>
            <a className="code" href={`${REPO}/tree/main`} target="_blank" rel="noreferrer">View source</a>
          </div>
        </div>
      </nav>
      <button type="button" className="themebtn" onClick={() => savePrefs({ theme: dark ? "light" : "dark" }).catch(() => {})}
        aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} title={dark ? "Light theme" : "Dark theme"}>{dark ? "☀" : "☾"}</button>
      <DesktopSetup desktop={desktop} open={setup} onClose={() => setSetup(false)} />
      {desktop !== undefined && !desktop?.shell && <Onboarding />}   {/* the desktop app has its own setup */}
      {Page && <main className="scroll"><Page sub={sub} go={go} /></main>}
      <Talk visible={view === "talk"} />
    </div>
  );
}
