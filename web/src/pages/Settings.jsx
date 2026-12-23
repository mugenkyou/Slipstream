import { useEffect, useRef, useState } from "react";
import ApiKeys from "../ApiKeys.jsx";
import { useDesktop } from "../Desktop.jsx";
import { NATIVE, signed } from "../api.js";
import { useMicOpen } from "../mic.js";
import { LanguagePick, Permissions, PhonePermissions, Pick, STYLES } from "../Personal.jsx";
import { Providers } from "../Providers.jsx";
import { savePrefs, usePrefs } from "../theme.js";
import { Card, Choice, Page, REPO, Status, ago, useApi } from "../ui.jsx";
import { MicTest, Recognition, SpeechTest } from "../VoiceSetup.jsx";
import { speak, stopSpeaking } from "../voice.js";
import { DeviceSection } from "./Devices.jsx";
import pkg from "../../package.json";

export const SECTIONS = [["appearance", "Appearance"], ["assistant", "Assistant"], ["ai", "AI and models"], ["voice", "Voice and audio"],
  ["devices", "Desktop and devices"], ["privacy", "Privacy and data"], ["about", "About"], ["advanced", "Advanced"]];
const INTRO = {
  appearance: "How Slipstream looks. Changes apply right away, everywhere you use it.",
  ai: "The outside services Slipstream may use: AI, speech, search, mail and calendar.",
  assistant: "Its name, how it answers and how it sounds.",
  voice: "How Slipstream hears you and speaks back.",
  devices: "This computer, your phone, and everything that has access.",
  privacy: "What Slipstream can see and use, what it asked you, and where your information is kept.",
  about: "Version, help and setup.",
  advanced: "For troubleshooting and technical users. Nothing here is needed for everyday use.",
};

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

function WakePhrase() {
  const [prefs, save, loaded] = usePrefs();
  const { data } = useApi("/api/v1/voice/wake", { every: 5000 });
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
      <label className="switch"><input type="checkbox" checked={prefs.wake_enabled !== false} disabled={!loaded} onChange={(e) => save({ wake_enabled: e.target.checked }).then(() => setNote({}), (x) => setNote({ error: x.message }))} />
        <span>Listen for the wake phrase<small>Only while the microphone is on. When this is off, the microphone takes one request and then switches itself off. Ctrl+Space turns it on and off on the PC.</small></span></label>
      <p className="muted" id="nicknamehint">{data && !data.installed
        ? "Hands-free listening needs a speech engine on this computer, so for now the microphone works as tap-to-talk. Install one under Voice and audio."
        : "While it waits for the phrase, speech is recognized on this computer only and then dropped. What you say with the phrase is handled as chosen under Speech recognition."}</p>
      {note.error && <p className="err" role="alert">{note.error}</p>}
      {note.ok && <small role="status">{note.ok}</small>}
    </Card>
  );
}

function SpokenVoice() {
  const [prefs, save, loaded] = usePrefs();
  const { data } = useApi("/api/v1/voice/voices", { every: 10000 });
  const [note, setNote] = useState("");
  const [speed, setSpeed] = useState(null);        // while dragging; saved when let go
  useEffect(() => () => stopSpeaking(), []);
  const set = (values) => save(values).then(() => setNote(""), (e) => setNote(`Couldn’t save: ${e.message}`));
  const say = async () => {
    setNote("Speaking…");
    const ok = await new Promise((resolve) => speak("Hello, this is Slipstream.", () => {}, resolve, "en-IN"));
    setNote(ok === false ? "No audio came back. Check the speech service under AI and models." : "");
  };
  const at = speed ?? prefs.tts_speed ?? 1, keep = () => { if (speed !== null) set({ tts_speed: speed }).then(() => setSpeed(null)); };
  return (
    <Card title="Slipstream’s voice" aside={data && <Status tone={data.provider ? "on" : ""}>{data.provider ? `Connected (${data.provider})` : "Not connected"}</Status>}>
      {data && !data.provider ? <p className="muted">Answers are shown but not read out. Connect a speech service under AI and models to hear them.</p> : <>
        {data?.voices.length > 1 && <div className="setting"><label htmlFor="ttsvoice">Voice</label>
          <select id="ttsvoice" value={data.voices.includes(prefs.tts_voice) ? prefs.tts_voice : ""} disabled={!loaded} onChange={(e) => set({ tts_voice: e.target.value })}>
            <option value="">Default{data.default ? ` (${data.default})` : ""}</option>
            {data.voices.map((v) => <option key={v} value={v}>{v}</option>)}
          </select></div>}
        {data?.speed && <div className="setting"><label htmlFor="ttsspeed">Speed: {at}×</label>
          <input id="ttsspeed" type="range" min="0.5" max="2" step="0.1" value={at} disabled={!loaded} onChange={(e) => setSpeed(Number(e.target.value))} onPointerUp={keep} onKeyUp={keep} onBlur={keep} /></div>}
        <div className="memrow"><button type="button" className="chip" onClick={say}>Test voice</button></div>
      </>}
      {note && <small role="status">{note}</small>}
    </Card>
  );
}

function Assistant() {
  return (
    <>
      <WakePhrase />
      <Card title="How Slipstream answers">
        <Pick id="reply_style" name="Response style" options={STYLES} hint="How long answers are, on every device." />
        <LanguagePick />
      </Card>
      <SpokenVoice />
    </>
  );
}

function Voice() {
  return (
    <>
      <Recognition />
      <Card title="Microphone" aside={<small className="muted">{NATIVE ? "This phone" : "This PC"}</small>}>{!NATIVE && <MicTest />}<SpeechTest /></Card>
      <WakePhrase />
      <SpokenVoice />
    </>
  );
}

const DECIDED = { approved: ["on", "You said yes"], rejected: ["", "You said no"], expired: ["", "No answer: not done"], cancelled: ["", "Cancelled"] };

function Allowed() {
  const mic = useMicOpen();
  return (
    <Card title="What Slipstream can use">
      {NATIVE ? <PhonePermissions /> : <Permissions extra={{ microphone: mic && <small className="okline" role="status">This window is using it now.</small> }} />}
    </Card>
  );
}

function Connected() {
  const { data } = useApi("/api/v1/keys");
  const on = data ? [...data.keys.filter((k) => k.set && (k.secret || k.private)), ...data.custom] : [];
  if (!data) return null;                            // not loaded: claim nothing
  return (
    <Card title="Connected services">
      {on.length === 0 && data.llm?.length > 0 ? <p className="muted">An AI service set up outside this screen ({data.llm.join(", ")}).</p> : on.length === 0 ? <p className="muted">None. Nothing you say or type is sent to another service.</p>
        : on.map((k) => <div className="devrow" key={k.name || k.id}><div>{k.label}</div><Status tone="on">Connected</Status></div>)}
      <a className="link" href="#settings/ai">Change under AI and models</a>
    </Card>
  );
}

function Decisions() {
  const { data, error } = useApi("/api/v1/approvals?status=decided", { every: 15000 });
  return (
    <Card title="Recent sensitive actions">
      <p className="muted">The last things that waited for your Yes. With message approval off, messages go out without appearing here; they are in Activity.</p>
      {error && <p className="err" role="alert">Couldn’t load them: {error}</p>}
      {data?.length === 0 && <p className="muted">None yet.</p>}
      {(data || []).map((a) => { const [tone, label] = DECIDED[a.status] || ["", a.status]; return (
        <div className="devrow" key={a.id}><div>{a.title}<small>{[a.target, ago(a.created_at)].filter(Boolean).join(" · ")}</small></div><Status tone={tone}>{label}</Status></div>); })}
    </Card>
  );
}

function Privacy({ go }) {
  const [prefs, save, loaded] = usePrefs();
  const [error, setError] = useState("");
  return (
    <>
      <Allowed />
      <Card title="Approvals">
        <label className="switch"><input type="checkbox" checked={prefs.approve_messages !== false} disabled={!loaded}
          onChange={(e) => save({ approve_messages: e.target.checked }).then(() => setError(""), (x) => setError(x.message))} />
          <span>Ask me before sending a message<small>When this is off, emails and chat messages go out without showing you first, and can’t be taken back. Payments and deletions still ask.</small></span></label>
        {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
      </Card>
      <Decisions />
      <Connected />
      <Card title="Where your data lives">
        <p>Your memory, settings, chats and keys are kept on the computer that runs Slipstream, not on a Slipstream server.</p>
        <p className="muted">When you connect an AI, speech or search service, the text or audio a request needs is sent to that service. Your location is never detected or stored.</p>
        <p className="muted">Permission: anything that spends money waits for your Yes, and so do messages unless you switch that off above. No answer counts as No.</p>
        <div className="memrow">
          <a className="chip" href={signed("/api/v1/knowledge/export.md")} target="_blank" rel="noreferrer">Export what Slipstream knows</a>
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
  const tabs = useRef(null);
  useEffect(() => { tabs.current?.querySelector(".on")?.scrollIntoView({ block: "nearest", inline: "center" }); }, [section]);     // the phone shows three at a time
  return (
    <Page title="Settings">
      <nav className="tabs" ref={tabs} aria-label="Settings sections">
        {SECTIONS.map(([id, l]) => <button key={id} type="button" className={section === id ? "on" : ""} aria-current={section === id} onClick={() => go(`settings/${id}`)}>{l}</button>)}
      </nav>
      <p className="muted">{INTRO[section]}</p>
      <div className="memrow phoneonly"><button className="chip" onClick={() => go("profile")}>Your profile</button><button className="chip" onClick={() => go("devices")}>Devices</button><button className="chip" onClick={() => go("automations")}>Automations</button><button className="chip" onClick={() => go("insights")}>Insights</button></div>
      {section === "appearance" && <Appearance />}
      {section === "assistant" && <Assistant />}
      {section === "ai" && <ApiKeys />}
      {section === "voice" && <Voice />}
      {section === "devices" && <DeviceSection />}
      {section === "privacy" && <Privacy go={go} />}
      {section === "about" && <About />}
      {section === "advanced" && <Advanced go={go} />}
    </Page>
  );
}
