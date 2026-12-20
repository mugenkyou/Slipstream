import { useEffect, useState } from "react";
import { NATIVE, api } from "./api.js";
import { stopSpeaking } from "./voice.js";
import Talk from "./pages/Talk.jsx";
import Today from "./pages/Today.jsx";
import You from "./pages/You.jsx";
import Activity from "./pages/Activity.jsx";
import Trace from "./pages/Trace.jsx";
import Evals from "./pages/Evals.jsx";
import { ProfileRow, ProfileSheet, Welcome } from "./AboutYou.jsx";
import { Onboarding, useDesktop } from "./Desktop.jsx";

const LINKS = [["Today", "today"], ["You", "you"], ["Activity", "activity"], ["Trace", "trace"], ["Evals", "evals"]];
const DEV_ONLY = new Set(["trace", "evals"]);       // developer pages: shown on the PC, hidden in the phone app / on small screens
const isPhone = () => Boolean(NATIVE) || matchMedia("(max-width: 760px)").matches;
const PAGES = { today: Today, you: You, activity: Activity, trace: Trace, evals: Evals };

export default function App() {
  const [view, setView] = useState(() => {
    const v = location.hash.slice(1) || "talk";
    return isPhone() && DEV_ONLY.has(v) ? "talk" : v;
  });
  const [phone, setPhone] = useState(isPhone);
  const [sheet, setSheet] = useState(false);
  const [desktop] = useDesktop();
  const [setup, setSetup] = useState(false);
  useEffect(() => {
    const open = () => setSetup(true);
    window.addEventListener("slipstream:setup", open);
    return () => window.removeEventListener("slipstream:setup", open);
  }, []);
  const onboarding = setup || Boolean(desktop?.shell && !desktop.onboarded);
  useEffect(() => {
    const open = () => setSheet(true);
    window.addEventListener("slipstream:open-profile", open);
    return () => window.removeEventListener("slipstream:open-profile", open);
  }, []);
  useEffect(() => {
    const m = matchMedia("(max-width: 760px)"), on = () => setPhone(isPhone());
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  const go = (v) => { setView(v); history.replaceState(null, "", v === "talk" ? location.pathname + location.search : `#${v}`); };
  const Page = PAGES[view];

  return (
    <div className="app">
      <nav className="side">
        <div className="brand"><img src={`${import.meta.env.BASE_URL}brand/slipstream-horizontal.svg`} alt="Slipstream" width="132" /></div>
        <button className={`nav ${view === "talk" ? "on" : ""}`} onClick={() => go("talk")}>Talk</button>
        {LINKS.filter(([, v]) => !(phone && DEV_ONLY.has(v))).map(([l, v]) => (
          <button key={v} className={`nav ${view === v ? "on" : ""}`} onClick={() => go(v)}>
            {l}
          </button>
        ))}
        <button className="nav stop-all" title="Stop everything Slipstream is doing"
          onClick={() => { stopSpeaking(); api("/api/v1/stop", { method: "POST" }).catch((e) => window.alert(`Couldn't stop: ${e.message}`)); }}>
          ■ Stop
        </button>
        <div className="foot">
          <ProfileRow />
        </div>
      </nav>
      <ProfileSheet open={sheet} onClose={() => setSheet(false)} />
      <Onboarding desktop={desktop} open={setup} onClose={() => setSetup(false)} />
      {desktop !== undefined && !onboarding && <Welcome />}
      {Page && <main className="scroll"><Page /></main>}
      <Talk visible={view === "talk"} />
    </div>
  );
}
