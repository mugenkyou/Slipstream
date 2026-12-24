import { useEffect, useRef, useState } from "react";
import ApiKeys from "../ApiKeys.jsx";
import { DesktopCard, useDesktop } from "../Desktop.jsx";
import { NATIVE, signed } from "../api.js";
import { useMicOpen } from "../mic.js";
import { ApprovalPick, LANGUAGES, LanguagePick, Permissions, PhonePermissions, Pick, STYLES, ScreenReading } from "../Personal.jsx";
import { Providers } from "../Providers.jsx";
import { savePrefs, usePrefs } from "../theme.js";
import { Card, Choice, REPO, Status, ago, useApi } from "../ui.jsx";
import { MicTest, Recognition, SpeechTest, WakeWords } from "../VoiceSetup.jsx";
import { speak, stopSpeaking } from "../voice.js";
import { Access, Bar, Phone, ThisPhone } from "./Devices.jsx";
import { PROFILE_ABOUT, ProfileBody } from "./Profile.jsx";
import { Updates } from "../Updates.jsx";

const THEMES = [["light", "Light"], ["dark", "Dark"], ["system", "System"]];
const DENSITIES = [["comfortable", "Comfortable"], ["compact", "Compact"]];
const MOTIONS = [["auto", "Follow system"], ["reduced", "Reduced"]];
const ENGINES = [["moonshine", "Moonshine"], ["whisper", "Whisper"], ["cloud", "Speech service"]];
const named = (options, value) => options.find(([v]) => v === value)?.[1] || "";

// Settings saved the moment they are picked, with the reason when one could not be.
function Choices({ rows }) {
  const [prefs] = usePrefs();
  const [error, setError] = useState("");
  return (
    <Card>
      {rows.map(([key, name, options]) => <Choice key={key} name={name} value={prefs[key]} options={options}
        onPick={(v) => savePrefs({ [key]: v }).then(() => setError(""), (e) => setError(e.message))} />)}
      {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
    </Card>
  );
}

function Approval() {
  const [prefs, save, loaded] = usePrefs();
  const [error, setError] = useState("");
  return (
    <Card>
      <ApprovalPick value={prefs.approve_messages} disabled={!loaded} onPick={(v) => save({ approve_messages: v }).then(() => setError(""), (x) => setError(x.message))} />
      {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
    </Card>
  );
}

function WakePhrase() {
  const [prefs, save, loaded] = usePrefs();
  const { data } = useApi("/api/v1/voice/wake", { every: 5000 });
  const [error, setError] = useState("");
  return (
    <Card>
      <WakeWords />
      <label className="switch"><input type="checkbox" checked={prefs.wake_enabled !== false} disabled={!loaded} onChange={(e) => save({ wake_enabled: e.target.checked }).then(() => setError(""), (x) => setError(x.message))} />
        <span>Listen for the wake phrase<small>In the Windows app Slipstream listens all the time, also after a restart and while its windows are closed. Press the microphone on the bar to mute it; Ctrl+Space lets you speak without the phrase. When this is off, the microphone opens only when you press it, for one request.</small></span></label>
      <p className={data && !data.installed ? "notice" : "muted"}>{data && !data.installed
        ? <>Not listening: the wake phrase needs a speech engine on this computer. Until then the microphone works as tap-to-talk. <a className="link" href="#settings/voice/recognition">Install one</a></>
        : "While it waits for the phrase, speech is recognized on this computer only and then dropped. What you say with the phrase is handled as chosen under Speech recognition."}</p>
      {error && <p className="err" role="alert">{error}</p>}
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
    <Card title="Speech service" aside={data && <Status tone={data.provider ? "on" : ""}>{data.provider ? `Connected (${data.provider})` : "Not connected"}</Status>}>
      {data && !data.provider ? <p className="muted">Answers are shown but not read out. Add a Sarvam key (or another speech service) under AI and models to hear them.</p> : <>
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

const Answers = () => <Card><Pick id="reply_style" name="Response style" options={STYLES} hint="How long answers are, on every device." /><LanguagePick /></Card>;
const Microphone = () => <Card>{!NATIVE && <MicTest />}<SpeechTest /></Card>;

const DECIDED = { approved: ["on", "You said yes"], rejected: ["", "You said no"], expired: ["", "No answer: not done"], cancelled: ["", "Cancelled"] };

function Allowed() {
  const mic = useMicOpen();
  return (
    <Card>
      {NATIVE ? <PhonePermissions /> : <Permissions extra={{ microphone: mic && <small className="okline" role="status">This window is using it now.</small> }} />}
    </Card>
  );
}

function Connected() {
  const { data } = useApi("/api/v1/keys");
  const on = data ? [...data.keys.filter((k) => k.set && (k.secret || k.private)), ...data.custom] : [];
  if (!data) return null;                            // not loaded: claim nothing
  return (
    <Card>
      {on.length === 0 && data.llm?.length > 0 ? <p className="muted">An AI service set up outside this screen ({data.llm.join(", ")}).</p> : on.length === 0 ? <p className="muted">None. Nothing you say or type is sent to another service.</p>
        : on.map((k) => <div className="devrow" key={k.name || k.id}><div>{k.label}</div><Status tone="on">Connected</Status></div>)}
      <a className="link" href="#settings/ai">Change under AI and models</a>
    </Card>
  );
}

function Decisions() {
  const { data, error } = useApi("/api/v1/approvals?status=decided", { every: 15000 });
  return (
    <Card>
      <p className="muted">With message approval off, messages go out without appearing here; they are in Activity.</p>
      {error && <p className="err" role="alert">Couldn’t load them: {error}</p>}
      {data?.length === 0 && <p className="muted">None yet.</p>}
      {(data || []).map((a) => { const [tone, label] = DECIDED[a.status] || ["", a.status]; return (
        <div className="devrow" key={a.id}><div>{a.title}<small>{[a.target, ago(a.created_at)].filter(Boolean).join(" · ")}</small></div><Status tone={tone}>{label}</Status></div>); })}
    </Card>
  );
}

function Data({ go }) {
  return (
    <Card>
      <p>Your memory, settings, chats and keys are kept on the computer that runs Slipstream, not on a Slipstream server.</p>
      <p className="muted">When you connect an AI, speech or search service, the text or audio a request needs is sent to that service. Your location is never detected or stored.</p>
      <p className="muted">There is no automatic data expiry: facts stay until you remove them.</p>
      <div className="memrow">
        <a className="chip" href={signed("/api/v1/knowledge/export.md")} target="_blank" rel="noreferrer">Export what Slipstream knows</a>
        <button type="button" className="chip" onClick={() => go("memory")}>Review or remove facts</button>
      </div>
    </Card>
  );
}

function DesktopApp() {
  const [desktop] = useDesktop();
  return desktop?.shell ? <DesktopCard /> : <Card><p className="muted">{desktop === undefined ? "Checking…" : "These are shown in the Slipstream window on the computer that runs it."}</p></Card>;
}

function About() {
  const { data } = useApi("/api/v1/build");
  const [desktop] = useDesktop();
  return (<>
    <Card>
      <p>Version {data?.version || "…"}{data?.build ? ` · built ${new Date(data.build * 1000).toLocaleDateString()}` : ""}</p>
      <div className="memrow">
        <a className="chip" href={REPO} target="_blank" rel="noreferrer">★ Star on GitHub</a>
        <a className="chip" href={`${REPO}/tree/main`} target="_blank" rel="noreferrer">View source</a>
        <a className="chip" href={`${REPO}#readme`} target="_blank" rel="noreferrer">Documentation</a>
        <a className="chip" href={`${REPO}/blob/main/LICENSE`} target="_blank" rel="noreferrer">License</a>
      </div>
      <div className="memrow"><button type="button" className="chip" onClick={() => window.dispatchEvent(new Event("slipstream:onboard"))}>Run setup again</button></div>
    </Card>
    {desktop && !NATIVE && <Updates />}
  </>);
}

// The technical parts, kept out of the everyday screens but never removed.
function Diagnostics({ go }) {
  const [desktop] = useDesktop();
  return (
    <Card>
      <p className="muted">Trace shows every internal step of recent requests. Evals shows test scores. Both open on the computer only.</p>
      <div className="memrow phonehide">
        <button type="button" className="chip" onClick={() => go("trace")}>Open Trace</button>
        <button type="button" className="chip" onClick={() => go("evals")}>Open Evals</button>
      </div>
      {desktop?.data_dir && <p className="muted">Data folder: <code>{desktop.data_dir}</code></p>}
    </Card>
  );
}

// Every setting has one screen of its own. An entry has a View, or items: a short list of entries. `value` is what is chosen now.
const APPROVAL = { id: "approval", name: "Message approval", about: "Whether Slipstream asks you before it sends a message.", value: (p) => (p.approve_messages ? "On" : "Off"), View: Approval };
const WAKE = { id: "wake", name: "Wake phrase", about: "What you call Slipstream, and whether it listens for that.", value: (p) => (p.wake_enabled === false ? "Off" : p.nickname), View: WakePhrase };
const SPEAKS = { id: "speaks", name: "Slipstream’s voice", about: "The voice that reads answers out, and how fast.", value: (p) => `Speed ${p.tts_speed ?? 1}×`, View: SpokenVoice };
const SETTINGS = [
  { id: "profile", name: "Profile", about: PROFILE_ABOUT, short: "Your name, picture and what Slipstream should know about you.", View: ProfileBody },
  { id: "appearance", name: "Appearance", about: "How Slipstream looks, everywhere you use it.", items: [
    { id: "theme", name: "Theme", about: "Light or dark colours. System follows your computer or phone.", value: (p) => named(THEMES, p.theme), View: () => <Choices rows={[["theme", "Theme", THEMES]]} /> },
    { id: "layout", name: "Density and motion", about: "How much fits on the screen, and how much moves.", value: (p) => `${named(DENSITIES, p.density)} · ${named(MOTIONS, p.motion)}`,
      View: () => <Choices rows={[["density", "Density", DENSITIES], ["motion", "Motion", MOTIONS]]} /> }] },
  { id: "assistant", name: "Assistant", about: "Its name, how it answers and how it sounds.", items: [WAKE,
    { id: "answers", name: "Response style and language", about: "How long answers are, and the language to fall back on.", value: (p) => `${named(STYLES, p.reply_style)} · ${named(LANGUAGES, p.language)}`, View: Answers }, SPEAKS] },
  { ...APPROVAL },
  { id: "ai", name: "AI and models", about: "The outside services Slipstream may use: AI, speech, search, mail and calendar.", find: "api keys screen reading vision", View: () => <><Card><ScreenReading /></Card><ApiKeys /></> },
  { id: "voice", name: "Voice and audio", about: "How Slipstream hears you and speaks back.", items: [
    { id: "recognition", name: "Speech recognition", about: "What turns your speech into text.", value: (p) => named(ENGINES, p.stt_engine), View: () => <Recognition /> },
    { id: "microphone", name: "Microphone", about: NATIVE ? "Try what this phone hears." : "Which microphone to use, and a test of what it hears.", value: (p) => (NATIVE ? "" : p.mic_label || "Windows default"), View: Microphone }, WAKE, SPEAKS] },
  { id: "devices", name: "Desktop and devices", about: "This computer, your phone, and everything that has access.", items: [
    ...(NATIVE ? [{ id: "this", name: "This phone", about: "What this phone allows, and the floating bubble.", View: ThisPhone }] : [
      { id: "app", name: "Desktop app", about: "Starting with Windows, phone access, restart and quit.", View: DesktopApp },
      { id: "bar", name: "Slipstream bar", about: "The bar on your screen, the pointer and the companion.", find: "island keep running", View: Bar },
      { id: "phone", name: "Phone", about: "Connect your Android phone and see whether it is in reach.", View: Phone }]),
    { id: "access", name: "Devices with access", about: "Everything that has signed in, and how to disconnect it.", View: Access }] },
  { id: "privacy", name: "Privacy and data", about: "What Slipstream can see and use, and where your information is kept.", items: [APPROVAL,
    { id: "permissions", name: "Permissions", about: "What Slipstream can use on this device right now.", View: Allowed },
    { id: "decisions", name: "Recent sensitive actions", about: "The last things that waited for your Yes.", View: Decisions },
    { id: "services", name: "Connected services", about: "The outside services that can receive something you say or type.", View: Connected },
    { id: "data", name: "Your data", about: "Where it is kept, how to export it and how to remove it.", View: Data }] },
  { id: "about", name: "About", about: "Version, updates, help and setup.", View: About },
  { id: "advanced", name: "Advanced", about: "For troubleshooting and technical users. Nothing here is needed for everyday use.", items: [
    { id: "engines", name: "Engines", about: "What runs each part of Slipstream.", View: Providers },
    { id: "diagnostics", name: "Diagnostics", about: "Developer pages and the data folder.", View: Diagnostics }] },
];

// Every entry once, with its address as the id. An entry on two screens (the wake phrase) is found at the first.
const ALL = SETTINGS.flatMap((s) => [s, ...(s.items || []).map((i) => ({ ...i, id: `${s.id}/${i.id}` }))])
  .filter((s, i, all) => all.findIndex((x) => x.name === s.name) === i);
const search = (text) => {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return ALL.filter((s) => { const hay = `${s.name} ${s.about} ${s.short || ""} ${s.find || ""}`.toLowerCase(); return words.every((w) => hay.includes(w)); });
};

function List({ items, at, go }) {
  const [prefs, , loaded] = usePrefs();
  return (
    <div className="list">
      {items.map((s) => { const value = loaded && s.value?.(prefs); return (      // not loaded yet: claim nothing
        <button type="button" className="setrow" key={s.id} data-id={s.id}
          onClick={() => s.id.split("/").forEach((_, i, all) => go(`${at}/${all.slice(0, i + 1).join("/")}`))}>
          <span><strong>{s.name}</strong><small>{s.short || s.about}</small></span>
          {value && <em>{value}</em>}<i aria-hidden="true">›</i>
        </button>); })}
    </div>
  );
}

// #settings is the list, #settings/voice a short list and #settings/voice/wake one setting. An address that no longer exists opens the nearest list.
export default function Settings({ sub, go }) {
  const [first, second] = sub.split("/");
  const group = SETTINGS.find((s) => s.id === first), item = group?.items?.find((s) => s.id === second);
  const here = item || group, path = ["settings", group?.id, item?.id].filter(Boolean).join("/");
  const back = item ? group.name : "Settings", up = item ? `settings/${group.id}` : "settings";
  const [prefs, , loaded] = usePrefs();
  const [find, setFind] = useState("");
  const found = !here && find.trim() ? search(find) : null;
  const page = useRef(null), before = useRef(path), leaving = useRef(false);
  useEffect(() => {
    const was = before.current;
    before.current = path; leaving.current = false;
    if (was === path) return;
    // Coming back lands on the entry you opened, going in on the new heading: the keyboard and a screen reader stay in place.
    const opened = was.startsWith(`${path}/`) && page.current.querySelector(`[data-id="${was.slice(path.length + 1).split("/")[0]}"]`);
    if (!opened) page.current.closest(".scroll").scrollTop = 0;
    (opened || page.current.querySelector("h1")).focus();
  }, [path]);
  const leave = () => {
    if (!history.state?.inside) { go(up); return; }
    if (!leaving.current) { leaving.current = true; history.back(); }          // once: a double click must not leave the app
  };
  const value = loaded && here?.value?.(prefs), View = here?.View;
  return (
    <section className="page settings" ref={page} key={path}>
      <header className="page-head">
        <div>
          {here && <button type="button" className="link back" onClick={leave} aria-label={`Back to ${back}`}>‹ {back}</button>}
          <h1 tabIndex={-1}>{here?.name || "Settings"}</h1>
          <p className="sub">{here ? here.about : "Pick something to see or change it."}</p>
        </div>
        {value && <Status tone={value === "Off" ? "" : "on"}>{value}</Status>}
      </header>
      {!here && <input className="search" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search settings" aria-label="Search settings" />}
      {found?.length === 0 && <p className="muted" role="status">No setting matches “{find.trim()}”.</p>}
      {View ? <View go={go} /> : found?.length !== 0 && <List items={found || here?.items || SETTINGS} at={path} go={go} />}
      {!here && <div className="memrow phoneonly"><button className="chip" onClick={() => go("devices")}>Devices</button><button className="chip" onClick={() => go("automations")}>Automations</button><button className="chip" onClick={() => go("insights")}>Insights</button></div>}
    </section>
  );
}
