import { useEffect, useState } from "react";
import { BASE, TOKEN, api } from "./api.js";
import ApiKeys from "./ApiKeys.jsx";
import { Card } from "./ui.jsx";

// The Windows app's own screens: first-run setup and Settings > Desktop and devices. Both use /api/v1/desktop, which answers only on
// the computer that runs Slipstream; a phone or another browser gets nothing and sees neither.
export function useDesktop(every = 4000) {
  const [state, setState] = useState(undefined);        // undefined = not known yet, null = not on this computer
  const [connected, setConnected] = useState(true);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try { const s = await api("/api/v1/desktop"); if (alive) { setState(s); setConnected(true); } }
      catch { if (alive) { setState((s) => s ?? null); setConnected(false); } }
    };
    load();
    const timer = setInterval(load, every);
    window.addEventListener("slipstream:desktop", load);
    return () => { alive = false; clearInterval(timer); window.removeEventListener("slipstream:desktop", load); };
  }, [every]);
  return [state, connected];
}

const change = async (body) => {
  await api("/api/v1/desktop", { method: "PUT", body: JSON.stringify(body) });
  window.dispatchEvent(new Event("slipstream:desktop"));
};

const Line = ({ ok, name, children, optional }) => (
  <div className="row">
    <span aria-hidden="true">{ok ? "✓" : optional ? "○" : "!"}</span>
    <span><strong>{name}{optional ? <span className="keypill">optional</span> : null}</strong><small>{children}</small></span>
  </div>
);

function useMicrophones() {
  const [count, setCount] = useState(null);
  useEffect(() => {          // only lists devices: nothing is recorded and Windows is not asked for the microphone
    navigator.mediaDevices?.enumerateDevices().then((d) => setCount(d.filter((x) => x.kind === "audioinput").length), () => setCount(0));
  }, []);
  return count;
}

function Readiness({ d }) {
  const mics = useMicrophones();
  const [online, setOnline] = useState(null);
  useEffect(() => { api("/api/v1/desktop/network").then((r) => setOnline(r.online), () => setOnline(false)); }, []);
  return (
    <div>
      <Line ok name="Slipstream service">Running on this PC, with everything it needs installed.</Line>
      <Line ok={d.llm.length > 0} optional name="AI provider">{d.llm.length ? `Connected: ${d.llm.join(", ")}` : "Not connected yet. The next step connects one."}</Line>
      <Line ok={online} name="Internet">{online === null ? "Checking…" : online ? "Connected." : "Not reachable. App and window commands still work."}</Line>
      <Line ok={mics > 0} optional name="Microphone">{mics === null ? "Checking…" : mics ? "Found. It stays off until you press a mic button." : "None found. You can type instead."}</Line>
      <Line ok={d.pc_control === "ready"} optional name="PC control">{d.pc_control === "ready" ? "Ready." : d.pc_control === "starting" ? "Starting (the first start downloads it)." : "Not available. Apps and links still open."}</Line>
      <Line ok={d.phone_online} optional name="Android companion">{d.phone_online ? "A phone is connected." : "No phone connected. Pair one any time."}</Line>
    </div>
  );
}

function VoiceStep({ d }) {
  const [result, setResult] = useState("");
  const test = async () => {
    setResult("Asking for the microphone…");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
      setResult("✓ The microphone works. It is off again.");
    } catch (e) {
      setResult(e.name === "NotAllowedError" ? "Blocked. Allow desktop apps under Windows Settings > Privacy & security > Microphone." : "No microphone could be opened.");
    }
  };
  return (
    <>
      <p className="muted">Press a mic button and speak; press it again to stop. Slipstream never listens before you do.</p>
      <Line ok={d.voice} optional name="Speech">{d.voice ? "Ready: speech to text and spoken replies." : "Needs a Sarvam key (or OpenAI voice). Add it in the previous step; typing works without it."}</Line>
      <Line optional name="Hands-free “Hey Slipstream” on this PC">A separate download, not part of this installer. See docs/WINDOWS.md.</Line>
      <div className="actions"><button className="chip" onClick={test}>Test microphone</button></div>
      {result && <p className="keymsg">{result}</p>}
    </>
  );
}

const TITLES = ["Welcome to Slipstream", "Is this PC ready?", "Connect an AI provider", "Voice", "Startup and your phone", "You’re set"];

export function Onboarding({ desktop, open, onClose }) {
  const [step, setStep] = useState(0);
  const [startup, setStartup] = useState(null);         // an explicit choice: nothing is preselected
  const [lan, setLan] = useState(null);
  const [error, setError] = useState("");
  const [me, setMe] = useState({ name: "", call_me: "" });      // optional: blank fields are not sent
  useEffect(() => { if (open) { setStep(0); setStartup(null); setLan(null); setError(""); } }, [open]);
  if (!desktop || !desktop.shell || (desktop.onboarded && !open)) return null;
  const lanChoice = lan ?? Boolean(desktop.lan_wanted);
  const last = step === TITLES.length - 1;

  async function next() {
    setError("");
    try {
      if (step === 4 && startup !== null && desktop.autostart.supported) await change({ autostart: startup });
      // phone access is saved last: changing it restarts the service, which reloads this window
      if (last) {
        const profile = Object.fromEntries(Object.entries(me).filter(([, v]) => v.trim()));
        if (Object.keys(profile).length) await api("/api/v1/profile", { method: "PUT", body: JSON.stringify(profile) });
        await change({ onboarded: true, lan: lanChoice }); onClose(); return;
      }
      setStep(step + 1);
    } catch (e) { setError(String(e.message || e)); }
  }

  return (
    <div className="modal-scrim setup">
      <section className="sheet" role="dialog" aria-modal="true" aria-label={TITLES[step]}>
        <small>Step {step + 1} of {TITLES.length}</small>
        <h3>{TITLES[step]}</h3>
        {step === 0 && (<>
          <p>Your personal AI assistant for your PC and phone.</p>
          <p className="muted">Ask in Telugu, Hindi or English. Slipstream can understand requests, work with apps on this PC, talk with you and connect to an Android phone. It asks before it sends a message or spends money.</p>
        </>)}
        {step === 1 && <Readiness d={desktop} />}
        {step === 2 && (<>
          <p className="muted">Without a key you can still open apps and sites, manage windows, set reminders and pair your phone. Answering questions and doing multi-step work needs a provider.</p>
          <ApiKeys />
        </>)}
        {step === 3 && <VoiceStep d={desktop} />}
        {step === 4 && (<>
          <p><strong>Would you like Slipstream to start automatically when you sign in to Windows?</strong></p>
          <div className="actions" role="radiogroup" aria-label="Start when I sign in">
            <button role="radio" aria-checked={startup === true} className={`chip ${startup === true ? "on" : ""}`} onClick={() => setStartup(true)}>Yes, start quietly</button>
            <button role="radio" aria-checked={startup === false} className={`chip ${startup === false ? "on" : ""}`} onClick={() => setStartup(false)}>No, I’ll open it myself</button>
          </div>
          <p className="muted">It starts in the system tray, by the clock, without opening a window. Closing or minimising the window also leaves Slipstream in the tray; right-click the icon to quit. You can change this any time in Settings &gt; Desktop and devices.</p>
          <label className="row"><input type="checkbox" checked={lanChoice} onChange={(e) => setLan(e.target.checked)} />
            <span><strong>Let my Android phone connect</strong><small>Devices on your Wi-Fi can then reach Slipstream on this PC. Leave off on shared or public networks. Windows may ask you to allow it.</small></span></label>
        </>)}
        {last && (<>
          <p>Setup is complete.</p>
          <Line ok={desktop.llm.length > 0} optional name="AI provider">{desktop.llm.length ? "Connected." : "Not connected: add a key later in Settings > AI and models."}</Line>
          <Line ok={desktop.voice} optional name="Voice">{desktop.voice ? "Ready." : "Not set up: you can type."}</Line>
          <div className="keyform">
            <label className="keylabel">Your name (optional)<input value={me.name} onChange={(e) => setMe({ ...me, name: e.target.value })} /></label>
            <label className="keylabel">What should I call you? (optional)<input value={me.call_me} onChange={(e) => setMe({ ...me, call_me: e.target.value })} /></label>
          </div>
          <p className="muted">Run this setup again from Settings &gt; Desktop and devices.</p>
        </>)}
        {error && <p className="keymsg bad">{error}</p>}
        <div className="actions">
          {step > 0 && <button className="chip" onClick={() => setStep(step - 1)}>Back</button>}
          <button className="chip primary" disabled={step === 4 && startup === null && desktop.autostart.supported} onClick={next}>
            {step === 0 ? "Get started" : last ? "Open Slipstream" : "Continue"}
          </button>
        </div>
      </section>
    </div>
  );
}

export function DesktopCard() {
  const [d, connected] = useDesktop();
  const [error, setError] = useState("");
  if (!d || !d.shell) return null;
  const run = (p) => { setError(""); p.catch((e) => setError(String(e.message || e))); };
  const command = (cmd) => run(api("/api/v1/desktop/command", { method: "POST", body: JSON.stringify({ cmd }) }));
  const qr = `${BASE}/api/v1/pair/qr.svg${TOKEN ? `?token=${encodeURIComponent(TOKEN)}` : ""}`;
  return (
    <Card title="Desktop app" aside={<small className="muted">Version {d.version}</small>}>
      <Line ok={connected} name="Service">{connected ? `Connected (port ${d.port}).` : "Not connected. Slipstream restarts it by itself."}</Line>
      <Line ok={d.llm.length > 0} optional name="AI provider">{d.llm.length ? `Configured: ${d.llm.join(", ")}` : "Not configured."}</Line>
      <Line ok={d.voice} optional name="Voice">{d.voice ? "Available." : "Not configured."}</Line>
      {d.autostart.supported && (
        <label className="row"><input type="checkbox" checked={d.autostart.enabled} onChange={(e) => run(change({ autostart: e.target.checked }))} />
          <span><strong>Start Slipstream when I sign in to Windows</strong>
            <small>{d.autostart.blocked ? "Switched off in Windows (Task Manager or Settings > Apps > Startup). Tick this to switch it back on." : "Starts quietly in the system tray."}</small></span></label>)}
      <label className="row"><input type="checkbox" checked={d.lan} onChange={(e) => run(change({ lan: e.target.checked }))} />
        <span><strong>Let my Android phone connect</strong><small>Open to devices on your Wi-Fi. Changing this restarts the service.</small></span></label>
      {d.lan && <div className="row"><img src={qr} alt="QR code to pair your phone" width="160" height="160" /><small>Scan with your phone on the same Wi-Fi, VPN off, then tap “Open Slipstream”.</small></div>}
      <p className="muted">To update or repair, run the newest Slipstream installer: your keys, memory and settings are kept. Data folder: {d.data_dir}</p>
      <div className="actions">
        <button className="chip" onClick={() => window.dispatchEvent(new Event("slipstream:setup"))}>Run setup again</button>
        <button className="chip" onClick={() => command("restart")}>Restart service</button>
        <button className="chip" onClick={() => command("quit")}>Quit Slipstream</button>
      </div>
      {error && <p className="keymsg bad">{error}</p>}
    </Card>
  );
}
