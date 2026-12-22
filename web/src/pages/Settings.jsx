import { useEffect, useRef, useState } from "react";
import ApiKeys from "../ApiKeys.jsx";
import { DesktopCard, useDesktop } from "../Desktop.jsx";
import { BASE, NATIVE, TOKEN, api, signed } from "../api.js";
import { Devices, Providers } from "../Providers.jsx";
import { savePrefs, usePrefs } from "../theme.js";
import { Card, Page, REPO, useApi } from "../ui.jsx";
import { speak, stopSpeaking } from "../voice.js";
import pkg from "../../package.json";

export const SECTIONS = [["appearance", "Appearance"], ["ai", "AI and models"], ["voice", "Voice and audio"],
  ["devices", "Desktop and devices"], ["privacy", "Privacy and data"], ["about", "About"], ["advanced", "Advanced"]];
const INTRO = {
  appearance: "How Slipstream looks. Changes apply right away, everywhere you use it.",
  ai: "The outside services Slipstream may use: AI, speech, search, mail and calendar.",
  voice: "Check that Slipstream can hear you and speak back.",
  devices: "This computer, your phone, and everything that has access.",
  privacy: "Where your information is kept, and how to see or remove it.",
  about: "Version, help and setup.",
  advanced: "For troubleshooting and technical users. Nothing here is needed for everyday use.",
};

const Choice = ({ name, value, options, onPick }) => (
  <div className="setting">
    <span>{name}</span>
    <div className="seg" role="radiogroup" aria-label={name}>
      {options.map(([v, l]) => <button key={v} type="button" role="radio" aria-checked={value === v} className={value === v ? "on" : ""} onClick={() => onPick(v)}>{l}</button>)}
    </div>
  </div>
);

function Appearance() {
  const [prefs] = usePrefs();
  const [error, setError] = useState("");
  const set = (key) => (v) => savePrefs({ [key]: v }).then(() => setError(""), (e) => setError(e.message));
  return (
    <Card title="Appearance" aside={<small className="muted">PC + phone</small>}>
      <Choice name="Theme" value={prefs.theme} onPick={set("theme")} options={[["light", "Light"], ["dark", "Dark"], ["system", "System"]]} />
      <Choice name="Density" value={prefs.density} onPick={set("density")} options={[["comfortable", "Comfortable"], ["compact", "Compact"]]} />
      <Choice name="Motion" value={prefs.motion} onPick={set("motion")} options={[["auto", "Follow system"], ["reduced", "Reduced"]]} />
      {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
    </Card>
  );
}

// Records nothing: shows the level while you speak, then lets the microphone go.
export function MicTest() {
  const [level, setLevel] = useState(0);
  const [note, setNote] = useState("");
  const [on, setOn] = useState(false);
  const stop = useRef(null);
  useEffect(() => () => stop.current?.(), []);
  const toggle = async () => {
    if (stop.current) { stop.current(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = new AudioContext(), analyser = ctx.createAnalyser();
      ctx.createMediaStreamSource(stream).connect(analyser);
      const data = new Uint8Array(analyser.fftSize);
      let heard = false;
      const timer = setInterval(() => {
        analyser.getByteTimeDomainData(data);
        const peak = Math.max(...data.map((v) => Math.abs(v - 128))) / 128;
        if (peak > 0.05 && !heard) { heard = true; setNote("I can hear you."); }
        setLevel(peak);
      }, 80);
      stop.current = () => {
        clearInterval(timer); stream.getTracks().forEach((t) => t.stop()); ctx.close();
        stop.current = null; setOn(false); setLevel(0);
      };
      setOn(true); setNote("Say something…");
    } catch { setNote("The microphone is blocked or missing. Allow it in the browser or in Windows privacy settings."); }
  };
  return (
    <div className="mictest">
      <button type="button" className="chip" onClick={toggle}>{on ? "Stop test" : "Test microphone"}</button>
      <div className="meter" aria-hidden="true"><i style={{ width: `${Math.min(100, level * 160)}%` }} /></div>
      {note && <small role="status">{note}</small>}
    </div>
  );
}

function WakePhrase() {
  const [prefs, save, loaded] = usePrefs();
  const { data } = useApi("/api/v1/voice/wake");
  const [draft, setDraft] = useState(null);        // null: not being edited, show the saved one
  const [note, setNote] = useState({});
  const name = draft ?? prefs.nickname ?? "";
  const submit = (e) => {
    e.preventDefault();
    save({ nickname: name }).then(() => { setDraft(null); setNote({ ok: "Saved. It works from the next sentence." }); }, (x) => setNote({ error: x.message }));
  };
  return (
    <Card title="Wake phrase">
      <form className="setting" onSubmit={submit}>
        <label htmlFor="nickname">Assistant nickname</label>
        <div className="memrow">
          <input id="nickname" value={name} maxLength={40} disabled={!loaded} autoComplete="off" spellCheck={false}
            aria-invalid={Boolean(note.error)} aria-describedby="nicknamehint" onChange={(e) => { setDraft(e.target.value); setNote({}); }} />
          <button type="submit" className="chip" disabled={draft === null || draft === prefs.nickname}>Save</button>
        </div>
      </form>
      <p>Say <strong>“Hey {name.trim() || "…"}”</strong>, then what you want. One or two English words, 3 to 20 letters.</p>
      <p className="muted" id="nicknamehint">{data && !data.hands_free
        ? "Hands-free listening is not installed on this computer, so the microphone works as tap-to-talk. To add it, run install.ps1 -Voice in the Slipstream folder."
        : "While it waits for the phrase, speech is recognized on this computer only and then dropped. What you say with the phrase is handled as chosen under Speech recognition."}</p>
      {note.error && <p className="err" role="alert">{note.error}</p>}
      {note.ok && <small role="status">{note.ok}</small>}
    </Card>
  );
}

const STT = { moonshine: "Moonshine (this PC, English)", whisper: "Whisper (this PC, English)", cloud: "Speech service (Telugu, Hindi and English)" };

function Recognition() {
  const [prefs, save, loaded] = usePrefs();
  const { data } = useApi("/api/v1/voice/wake", { every: 4000 });
  const [error, setError] = useState("");
  const using = data?.using;
  return (
    <Card title="Speech recognition">
      <div className="setting">
        <label htmlFor="sttengine">Turn my speech into text with</label>
        <select id="sttengine" value={prefs.stt_engine} disabled={!loaded} aria-describedby="stthint"
          onChange={(e) => { setError(""); save({ stt_engine: e.target.value }).catch((x) => setError(x.message)); }}>
          {Object.entries(STT).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </div>
      {using?.engine && prefs.stt_engine !== "cloud" && <p>Running now: <strong>{using.engine}</strong> ({using.model}).</p>}
      {using?.note && prefs.stt_engine !== "cloud" && using.engine !== prefs.stt_engine && <p className="err" role="alert">{prefs.stt_engine} could not load, so {using.engine} is used instead: {using.note}</p>}
      <p className="muted" id="stthint">{data && !data.hands_free
        ? "The local engines are not installed on this computer, so your speech service is used. To add them, run install.ps1 -Voice in the Slipstream folder."
        : prefs.stt_engine === "cloud" ? "What you say to Slipstream is sent to your speech service. Pick this to speak Telugu or Hindi."
          : "What you say on this PC stays on it. These engines only know English: Telugu or Hindi comes out as English words you did not say, so pick the speech service for those."}</p>
      {error && <p className="err" role="alert">{error}</p>}
    </Card>
  );
}

function Voice() {
  const [prefs] = usePrefs();
  const { data } = useApi("/api/v1/config");
  const [note, setNote] = useState("");
  useEffect(() => () => stopSpeaking(), []);
  const say = async () => {
    setNote("Speaking…");
    const ok = await new Promise((resolve) => speak("Hello, this is Slipstream.", () => {}, resolve, "en-IN"));
    setNote(ok === false ? "No audio came back. Check the speech provider." : "");
  };
  return (
    <Card title="Voice and audio">
      <div className="health"><i className={data?.voice_stt ? "up" : ""} /><span>Speech service (hosted)</span><small>{data ? (data.voice_stt ? `ready (${data.voice_provider})` : "not connected: add a speech service under AI and models") : "…"}</small></div>
      <div className="health"><i className={data?.voice_tts ? "up" : ""} /><span>Text to speech</span><small>{data ? (data.voice_tts ? "ready" : "not connected") : "…"}</small></div>
      <MicTest />
      <div className="memrow"><button type="button" className="chip" onClick={say}>Play a test sentence</button>{note && <small role="status">{note}</small>}</div>
      <p className="muted">Hands-free: tap the microphone on Talk and start with “Hey {prefs.nickname}”. There it mutes itself after two quiet minutes. Speech works on the PC and the phone.</p>
    </Card>
  );
}

function Desktop() {
  const [s, setS] = useState(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    api("/api/v1/slipstream").then(setS).catch((e) => setNote(e.message));
  }, []);
  const put = async (path, change, set) => {
    setNote("");
    try { const r = await api(path, { method: "PUT", body: JSON.stringify(change) }); set((p) => ({ ...p, ...r })); }
    catch (e) { setNote(e.message); }
  };
  const save = (change) => put("/api/v1/slipstream", change, setS);
  return (
    <Card title="Slipstream bar" aside={<small className="muted">This PC · applies right away</small>}>
      {!s?.available ? <p className="muted">{s ? "The bar is only available on the Windows computer that runs Slipstream, with the desktop app installed." : "Checking…"}</p> : <>
        <div className="health"><i className={s.running ? "up" : ""} /><span>Slipstream bar</span><small>{s.running ? "running" : "not running"}</small></div>
        <Choice name="Desktop look" value={s.style || "bar"} onPick={(style) => save({ style })} options={[["bar", "Bar"], ["round", "Round"]]} />
        {[["cursor_everywhere", "Slipstream pointer while Slipstream is working", "At rest you keep your own Windows pointer."],
          ["companion", "Floating companion", "The mascot follows your mouse."]].map(([key, name, hint]) => (
          <label className="switch" key={key}><input type="checkbox" checked={Boolean(s[key])} onChange={(e) => save({ [key]: e.target.checked })} /><span>{name}<small>{hint}</small></span></label>
        ))}
        <div className="memrow"><button type="button" className="chip" onClick={() => save({ install_cursor_scheme: true })}>Install the Slipstream cursor scheme…</button></div>
        <small>The scheme is a Windows-wide pointer set: if you pick it, the arrow stays Slipstream even at rest.</small>
      </>}
      {note && <p className="err" role="alert">{note}</p>}
    </Card>
  );
}

// "Sync now": says what it is doing and what it found (the phone reports back through window.__native.syncDone).
function SyncNow() {
  const [note, setNote] = useState("");
  useEffect(() => { window.__native = { ...(window.__native || {}), syncDone: (m) => setNote(String(m || "Done")) }; }, []);
  return (
    <>
      <button className="chip" onClick={() => { setNote("Syncing…"); NATIVE.syncNow(); }}>Sync now</button>
      {note && <small className="muted" role="status" style={{ flexBasis: "100%" }}>{note}</small>}
    </>
  );
}

// Messenger-style floating head over other apps (Android app only). Turning it on needs "Display over other apps",
// which only you can grant; the toggle takes you to that screen and picks up the change when you come back.
function FloatingBubble() {
  const read = () => { try { return JSON.parse(NATIVE.bubbleState()); } catch { return null; } };
  const [st, setSt] = useState(read);
  useEffect(() => { const t = setInterval(() => setSt(read()), 1500); return () => clearInterval(t); }, []);
  if (!st || typeof NATIVE.setBubble !== "function") return null;
  const on = st.enabled && st.permission;
  const flip = () => { NATIVE.setBubble(!on); setTimeout(() => setSt(read()), 600); };
  return (
    <div className="bubblerow">
      <div>
        <strong>Floating bubble</strong>
        <small>{on ? (st.running ? "On: a round button stays over your apps. Hold it 3 seconds to talk hands-free, tap it to mute, drag it to the × to turn it off." : "On, starting…")
          : st.enabled && !st.permission ? "Allow “Display over other apps” for Slipstream, then come back." : "A small round button that stays over other apps and shows what Slipstream is doing."}</small>
      </div>
      <button className={`chip ${on ? "" : "primary"}`} onClick={flip}>{on ? "Turn off" : st.enabled && !st.permission ? "Open settings" : "Turn on"}</button>
    </div>
  );
}

export function Pairing() {
  return (
    <div className="pairing">
      <img src={signed("/api/v1/pair/qr.svg")} width="150" height="150" alt="QR code to connect a phone" />
      <p className="muted">Scan with your phone’s camera (same Wi-Fi, VPN off), then tap “Open Slipstream”. It joins the same agent and memory.</p>
    </div>
  );
}

function DeviceSection() {
  return (
    <>
      {NATIVE ? (
        <Card title="This phone" aside={<small className="muted">Phone only</small>}>
          <p className="muted">“Phone hands” lets Slipstream tap and type for you. “Notifications” lets it read your notifications. Android asks you before either one is switched on.</p>
          <div className="actions">
            <button className="chip" onClick={() => NATIVE.openAccessibility()}>Phone hands</button>
            <button className="chip" onClick={() => NATIVE.openNotificationAccess()}>Notifications</button>
            <SyncNow />
            <button className="chip" onClick={() => NATIVE.openSettings()}>Server</button>
          </div>
          <FloatingBubble />
        </Card>
      ) : <><DesktopCard /><Desktop /><Card title="Connect a phone"><Pairing /></Card></>}
      <Devices />
    </>
  );
}

function Privacy({ go }) {
  const [prefs, save, loaded] = usePrefs();
  const [error, setError] = useState("");
  return (
    <>
      <Card title="Messages">
        <label className="switch"><input type="checkbox" checked={prefs.approve_messages !== false} disabled={!loaded}
          onChange={(e) => save({ approve_messages: e.target.checked }).then(() => setError(""), (x) => setError(x.message))} />
          <span>Ask me before sending a message<small>When this is off, emails and chat messages go out without showing you first, and can’t be taken back. Payments and deletions still ask.</small></span></label>
        {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
      </Card>
      <Card title="Where your data lives">
        <p>Your memory, settings, chats and keys are kept on the computer that runs Slipstream, not on a Slipstream server.</p>
        <p className="muted">When you connect an AI, speech or search service, the text or audio a request needs is sent to that service. Your location is never detected or stored.</p>
        <p className="muted">Permission: anything that spends money waits for your Yes, and so do messages unless you switch that off above. No answer counts as No.</p>
        <div className="memrow">
          <a className="chip" href={`${BASE}/api/v1/knowledge/export.md${TOKEN ? `?token=${encodeURIComponent(TOKEN)}` : ""}`} target="_blank" rel="noreferrer">Export what Slipstream knows</a>
          <button type="button" className="chip" onClick={() => go("memory")}>Review or remove facts</button>
        </div>
      </Card>
      <p className="muted">There is no automatic data expiry: facts stay until you remove them.</p>
    </>
  );
}

function About() {
  const { data } = useApi("/api/v1/build");
  return (
    <Card title="About Slipstream">
      <p>Version {pkg.version}{data?.build ? ` · built ${new Date(data.build * 1000).toLocaleDateString()}` : ""}</p>
      <div className="memrow">
        <a className="chip" href={REPO} target="_blank" rel="noreferrer">★ Star on GitHub</a>
        <a className="chip" href={`${REPO}/tree/main`} target="_blank" rel="noreferrer">View source</a>
        <a className="chip" href={`${REPO}#readme`} target="_blank" rel="noreferrer">Documentation</a>
        <a className="chip" href={`${REPO}/blob/main/LICENSE`} target="_blank" rel="noreferrer">License</a>
      </div>
      <div className="memrow"><button type="button" className="chip" onClick={() => window.dispatchEvent(new Event("slipstream:onboard"))}>Run setup again</button></div>
    </Card>
  );
}

// The technical parts, kept out of the everyday screens but never removed.
function Advanced({ go }) {
  const [desktop] = useDesktop();
  return (
    <>
      <Providers />
      <Card title="Diagnostics">
        <p className="muted">Trace shows every internal step of recent requests. Evals shows test scores. Both are for developers.</p>
        <div className="memrow phonehide">
          <button type="button" className="chip" onClick={() => go("trace")}>Open Trace</button>
          <button type="button" className="chip" onClick={() => go("evals")}>Open Evals</button>
        </div>
        {desktop?.data_dir && <p className="muted">Data folder: <code>{desktop.data_dir}</code></p>}
      </Card>
    </>
  );
}

export default function Settings({ sub, go }) {
  const section = SECTIONS.some(([id]) => id === sub) ? sub : "appearance";
  return (
    <Page title="Settings">
      <nav className="tabs" aria-label="Settings sections">
        {SECTIONS.map(([id, l]) => <button key={id} type="button" className={section === id ? "on" : ""} aria-current={section === id} onClick={() => go(`settings/${id}`)}>{l}</button>)}
      </nav>
      <p className="muted">{INTRO[section]}</p>
      <div className="memrow phoneonly"><button className="chip" onClick={() => go("profile")}>Your profile</button><button className="chip" onClick={() => go("insights")}>Insights</button></div>
      {section === "appearance" && <Appearance />}
      {section === "ai" && <ApiKeys />}
      {section === "voice" && <><WakePhrase /><Recognition /><Voice /></>}
      {section === "devices" && <DeviceSection />}
      {section === "privacy" && <Privacy go={go} />}
      {section === "about" && <About />}
      {section === "advanced" && <Advanced go={go} />}
    </Page>
  );
}
