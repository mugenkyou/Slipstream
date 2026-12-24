import { useEffect, useRef, useState } from "react";
import { NATIVE, api } from "./api.js";
import { inputs, openMic } from "./mic.js";
import { savePrefs, usePrefs } from "./theme.js";
import { Card, Status, useApi } from "./ui.jsx";
import { startRecording, transcribe } from "./voice.js";
import { wake } from "./wake.js";

const URL = "/api/v1/speech/engines";
const STATE = { installed: ["on", "Installed"], update: ["on", "Update available"], broken: ["bad", "Requires attention"], not_installed: ["", "Not installed"] };
const DOING = { install: "Installing", update: "Updating", repair: "Repairing", verify: "Checking", uninstall: "Removing" };
const mb = (n) => (n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.round(n / 1e3)} KB`);

export function useEngines() {
  const { data, error, reload } = useApi(URL, { every: 1500 });
  return { data, error, reload };
}

function Progress({ job, onCancel }) {
  const known = job.total > 0;
  const text = job.stage === "model" && known ? `${job.text}: ${mb(job.done)} of ${mb(job.total)}` : job.text;
  return (
    <div className="engjob">
      <span role="status">{text || "Working…"}</span>
      {/* without a known size there is no bar: a moving one would be made up */}
      {known && <div className="meter" role="progressbar" aria-label={text} aria-valuemin="0" aria-valuemax={job.total} aria-valuenow={job.done}><i style={{ width: `${(job.done / job.total) * 100}%` }} /></div>}
      {job.action !== "uninstall" && <button type="button" className="chip" onClick={onCancel}>Cancel</button>}
    </div>
  );
}

function Log() {
  const [lines, setLines] = useState(null);
  const show = (e) => { if (e.target.open) api(`${URL}/log`).then((r) => setLines(r.log), (x) => setLines([x.message])); };
  return <details className="more" onToggle={show}><summary>Installation log</summary><pre className="englog" tabIndex={0}>{lines ? lines.join("\n") || "Nothing was written." : "Loading…"}</pre></details>;
}

function Engine({ engine, data, act, choose }) {
  const [removing, setRemoving] = useState(false);
  const { job } = data;
  const mine = job.engine === engine.id, running = mine && job.running, busy = job.running;
  const here = engine.state === "installed" || engine.state === "update", selected = data.selected === engine.id;
  const [tone, label] = STATE[engine.state];
  const others = data.engines.filter((e) => e.id !== engine.id && (e.state === "installed" || e.state === "update"));
  const remove = (then) => { setRemoving(false); act(engine.id, "uninstall", then ? { then } : {}); };
  const download = engine.size_mb + (engine.runtime ? 0 : data.runtime_mb);
  return (
    <article className={`engine ${selected && here ? "on" : ""}`} aria-label={engine.name}>
      <header>
        <div><strong>{engine.name}</strong><small>{engine.model} · {engine.by} · {engine.licence}</small></div>
        <div className="engpills">{selected && here && <Status tone="on">Selected</Status>}<Status tone={tone}>{label}</Status></div>
      </header>
      <p className="muted">{engine.note} Understands {engine.languages.join(", ")} only. {here ? `Model: ${engine.size_mb} MB.`
        : `Download: ${engine.size_mb} MB${engine.runtime ? "" : `, and about ${data.runtime_mb} MB on disk for the programs that run it (once for all engines)`}.`}</p>
      {engine.state === "broken" && !running && <p className="err" role="alert">{engine.problem}</p>}
      {mine && !running && job.error && engine.state !== "broken" && <p className="err" role="alert">{job.error}</p>}
      {mine && !running && job.cancelled && <p className="muted" role="status">Cancelled. What was downloaded is kept, so installing again goes on from there.</p>}
      {mine && !running && job.action === "verify" && !job.error && !job.cancelled && <p className="okline" role="status">✓ Every file is intact and it read the test recording.</p>}
      {running ? <><p><strong>{DOING[job.action]}…</strong></p><Progress job={job} onCancel={() => act("cancel")} /></> : removing ? (
        <div role="group" aria-label={`Uninstall ${engine.name}`}>
          <p>{selected ? "This engine is in use. What should turn your speech into text instead?" : `Remove the ${engine.name} model from this computer?`}{engine.shared ? " Another program downloaded this copy, so its files stay." : ""}</p>
          <div className="memrow">
            {selected ? <>
              {others.map((e) => <button key={e.id} type="button" className="chip" onClick={() => remove(e.id)}>{e.name}, on this PC</button>)}
              <button type="button" className="chip" onClick={() => remove("cloud")}>My speech service (sends recordings online)</button>
            </> : <button type="button" className="chip" onClick={() => remove()}>Uninstall</button>}
            <button type="button" className="chip" onClick={() => setRemoving(false)}>Keep it</button>
          </div>
        </div>
      ) : (
        <div className="memrow">
          {engine.state === "not_installed" && <button type="button" className="chip primary" disabled={busy || data.free_mb < download} onClick={() => act(engine.id, "install")}>{engine.partial ? "Continue installing" : "Install"}</button>}
          {engine.state === "broken" && <><button type="button" className="chip primary" disabled={busy} onClick={() => act(engine.id, "install")}>Retry</button>
            <button type="button" className="chip" disabled={busy} onClick={() => act(engine.id, "repair")}>Repair</button></>}
          {engine.state === "update" && <button type="button" className="chip primary" disabled={busy} onClick={() => act(engine.id, "update")}>Update</button>}
          {here && !selected && <button type="button" className="chip primary" onClick={() => choose(engine.id)}>Use {engine.name}</button>}
          {here && <button type="button" className="chip" disabled={busy} onClick={() => act(engine.id, "verify")}>Test engine</button>}
          {here && <button type="button" className="chip" disabled={busy} onClick={() => act(engine.id, "repair")}>Repair</button>}
          {engine.state !== "not_installed" && <button type="button" className="chip" disabled={busy} onClick={() => setRemoving(true)}>Uninstall</button>}
          {engine.state === "not_installed" && data.free_mb < download && <small className="err">Needs {download} MB free; this drive has {data.free_mb} MB.</small>}
        </div>
      )}
      {mine && (running || job.error) && <Log />}
    </article>
  );
}

const usable = (e) => e.state === "installed" || e.state === "update";

// The last press of setup's voice step: download Whisper unless an engine is here, or on its way, already.
export async function installVoice() {
  const data = await api(URL).catch(() => null);           // not this computer's own window: nothing to install from here
  if (!data || data.job.running || data.engines.some(usable)) return;
  const whisper = data.engines.find((e) => e.id === "whisper"), need = whisper.size_mb + (whisper.runtime ? 0 : data.runtime_mb);
  if (data.free_mb < need) throw new Error(`the voice model needs ${need} MB and this drive has ${data.free_mb} MB free. Untick it to go on without voice.`);
  if (data.selected !== "cloud") await savePrefs({ stt_engine: "whisper" });        // with the speech service chosen, Whisper only listens for the name
  await api(`${URL}/whisper/install`, { method: "POST", body: "{}" });
}

export function VoiceOffer({ value, onPick }) {
  const { data } = useEngines();
  if (!data) return null;
  const here = data.engines.find(usable), whisper = data.engines.find((e) => e.id === "whisper"), { job } = data;
  if (here) return <p className="okline" role="status">✓ {here.name} is installed, so Slipstream can hear you call it.</p>;
  if (job.running) return <p className="okline" role="status">{job.text || "Downloading"}… You can go on with setup.</p>;
  return (
    <label className="switch"><input type="checkbox" checked={value} onChange={(e) => onPick(e.target.checked)} />
      <span>Download the voice model (recommended)<small>Slipstream needs it to hear you call it by name. Whisper: a {whisper.size_mb} MB download, plus about {data.runtime_mb} MB on disk for the programs that run it. It starts when you press Continue and goes on in the background. Your voice then stays on this PC.</small></span></label>
  );
}

// How this computer writes the name down when this person says it. When that is something else, it can be taught.
function NameTest({ name }) {
  const [prefs, save] = usePrefs();
  const [heard, setHeard] = useState(null);
  const [error, setError] = useState("");
  const taught = prefs.wake_heard ? prefs.wake_heard.split("|") : [];
  const put = (list) => save({ wake_heard: list.join("|") }).then(() => { setHeard(heard && { ...heard, known: list.length > 0 }); setError(""); }, (x) => setError(x.message));
  return (<>
    <SpeechTest listening="name" name="Test my name" hint={`Press, say only “${name}”, press again.`} onResult={(r) => { setHeard(r); setError(""); }} />
    {heard && (heard.known ? <p className="okline" role="status">✓ Slipstream answers to that.</p>
      : <p className="notice" role="status">That isn’t how the name is written. If you did say it, teach Slipstream how it sounds from you. <button type="button" className="chip primary" onClick={() => put([...taught, heard.spelling])}>Answer to “{heard.spelling}” too</button></p>)}
    {taught.length > 0 && <p className="muted">Taught by you: {taught.map((t) => `“${t}”`).join(", ")}. <button type="button" className="link" onClick={() => put([])}>Forget</button></p>}
    {error && <p className="err" role="alert">{error}</p>}
  </>);
}

// What wakes Slipstream: its name, "Slipstream" too unless switched off, and the word that may come before them.
// onDraft: setup saves what was typed with Continue.
export function WakeWords({ onDraft }) {
  const [prefs, save, loaded] = usePrefs();
  const [draft, setDraft] = useState({});          // only what is being edited
  const [note, setNote] = useState({});
  useEffect(() => onDraft?.(draft), [draft]); // eslint-disable-line
  const at = (key) => draft[key] ?? prefs[key] ?? "", name = at("nickname").trim() || "…", hello = at("greeting").trim() || "…";
  const edit = (key) => ({ value: at(key), disabled: !loaded, autoComplete: "off", spellCheck: false, "aria-describedby": "wakehint",
    onChange: (e) => { setDraft({ ...draft, [key]: e.target.value }); setNote({}); } });
  const put = (values) => save(values).then(() => { if (values.nickname) wake.phrase = values.nickname.trim(); setDraft({}); setNote({ ok: "Saved. It works from the next sentence." }); }, (x) => setNote({ error: x.message }));
  return (<>
    <form onSubmit={(e) => { e.preventDefault(); put(draft); }}>
      <div className="setting"><label htmlFor="nickname">Assistant nickname</label><input id="nickname" maxLength={40} {...edit("nickname")} /></div>
      <div className="setting"><label htmlFor="greeting">Greeting (optional to say)</label><input id="greeting" maxLength={12} {...edit("greeting")} /></div>
      {Object.keys(draft).length > 0 && <button type="submit" className="chip primary">Save</button>}
    </form>
    <p id="wakehint">Say <strong>“{name}”</strong> or <strong>“{hello} {name}”</strong>{prefs.wake_slipstream !== false && <>, or <strong>“Slipstream”</strong></>}, then what you want.</p>
    <label className="switch"><input type="checkbox" checked={prefs.wake_slipstream !== false} disabled={!loaded} onChange={(e) => put({ ...draft, wake_slipstream: e.target.checked })} />
      <span>Also answer to “Slipstream”</span></label>
    {note.error && <p className="err" role="alert">{note.error}</p>}
    {note.ok && <small role="status">{note.ok}</small>}
    {!onDraft && !Object.keys(draft).length && <NameTest key={prefs.nickname} name={name} />}
  </>);
}

// Moonshine and Whisper on this PC, and the hosted service. Installing and choosing are separate; nothing changes silently.
export function Recognition({ setup = false }) {
  const { data, error, reload } = useEngines();
  const [prefs, , loaded] = usePrefs();
  const config = useApi("/api/v1/config", { every: 5000 });
  const [problem, setProblem] = useState("");
  const act = async (engine, action, body) => {
    setProblem("");
    try { await api(engine === "cancel" ? `${URL}/cancel` : `${URL}/${engine}/${action}`, { method: "POST", body: JSON.stringify(body || {}) }); }
    catch (e) { setProblem(e.message); }
    reload();
  };
  const set = (values) => { setProblem(""); savePrefs(values).then(reload, (e) => setProblem(e.message)); };
  const Frame = setup ? "div" : Card, frame = setup ? { className: "enginelist" } : { title: "Engines", aside: <small className="muted">This PC</small> };
  if (!data) return <Frame {...frame}><p className="muted">{error ? "Speech engines are installed on the computer that runs Slipstream, from its own window." : "Checking what is installed…"}</p></Frame>;
  const name = (id) => data.engines.find((e) => e.id === id)?.name || id;
  const cloud = config.data?.voice_stt, using = data.using;
  const instead = data.selected !== "cloud" && data.effective && data.effective !== data.selected;
  const failed = using?.note && data.selected !== "cloud" && using.engine !== data.selected;
  return (
    <Frame {...frame}>
      <p role="status">Now: <strong>{data.effective === "cloud" ? "your speech service (online)" : data.effective ? `${name(using?.engine || data.effective)}, on this PC` : "nothing can turn speech into text yet"}</strong>.
        {data.selected === "cloud" && !cloud && " Connect a speech service under AI and models, or choose an engine on this PC."}</p>
      {instead && !failed && <p className="notice">{name(data.selected)} is not installed, so {data.effective === "cloud" ? "recordings go to your speech service. Install an engine below to keep them on this PC" : `${name(data.effective)} is used`}.</p>}
      {failed && <p className="notice bad" role="alert">Fallback is active: {name(data.selected)} could not load, so {name(using.engine)} is used instead. {using.note}</p>}
      {data.engines.map((e) => <Engine key={e.id} engine={e} data={data} act={act} choose={(id) => set({ stt_engine: id })} />)}
      <article className={`engine ${data.selected === "cloud" ? "on" : ""}`} aria-label="Speech service">
        <header><div><strong>Speech service</strong><small>Online · Telugu, Hindi and English</small></div>
          <div className="engpills">{data.selected === "cloud" && <Status tone="on">Selected</Status>}<Status tone={cloud ? "on" : ""}>{cloud ? "Connected" : "Not connected"}</Status></div></header>
        <p className="muted">What you say to Slipstream is sent to the service. Needed for Telugu and Hindi: the engines on this PC turn those into English words you did not say.</p>
        {data.selected !== "cloud" && <div className="memrow"><button type="button" className="chip" disabled={!cloud} onClick={() => set({ stt_engine: "cloud" })}>Use the speech service</button></div>}
      </article>
      {!setup && <label className="switch"><input type="checkbox" checked={prefs.stt_fallback !== false} disabled={!loaded} onChange={(e) => set({ stt_fallback: e.target.checked })} />
        <span>If my engine cannot load, use the other one on this PC<small>You are told when that happens. Recordings never go online instead.</small></span></label>}
      {problem && <p className="err" role="alert">{problem}</p>}
    </Frame>
  );
}

// Records nothing: shows the level while you speak, then lets the microphone go.
export function MicTest() {
  const [prefs, , loaded] = usePrefs();
  const [level, setLevel] = useState(0);
  const [note, setNote] = useState("");
  const [on, setOn] = useState(false);
  const [found, setFound] = useState([]);
  const stop = useRef(null);
  const list = () => navigator.mediaDevices && inputs().then(setFound, () => {});
  useEffect(() => {
    list();
    navigator.mediaDevices?.addEventListener?.("devicechange", list);
    return () => { stop.current?.(); navigator.mediaDevices?.removeEventListener?.("devicechange", list); };
  }, []);
  const toggle = async () => {
    if (stop.current) { stop.current(); return; }
    try {
      const stream = await openMic(true);
      list();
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
  const missing = prefs.mic_label && found.length > 0 && !found.some((d) => d.label === prefs.mic_label);
  return (
    <div className="mictest">
      {!NATIVE && found.length > 0 && (
        <div className="setting"><label htmlFor="micpick">Microphone</label>
          <select id="micpick" value={prefs.mic_label || ""} disabled={!loaded} onChange={(e) => { stop.current?.(); savePrefs({ mic_label: e.target.value }).catch((x) => setNote(x.message)); }}>
            <option value="">Windows default</option>
            {missing && <option value={prefs.mic_label}>{prefs.mic_label} (not plugged in: the default is used)</option>}
            {found.map((d) => <option key={d.deviceId} value={d.label}>{d.label}</option>)}
          </select></div>)}
      <button type="button" className="chip" onClick={toggle}>{on ? "Stop test" : "Test microphone"}</button>
      <div className="meter" aria-hidden="true"><i style={{ width: `${Math.min(100, level * 160)}%` }} /></div>
      {note && <small role="status">{note}</small>}
    </div>
  );
}

// A real sentence through the real path: the same recording, engine and rules as the Talk screen, but nothing is done with it.
export function SpeechTest({ onHeard, onResult, listening, name = "Test speech recognition", hint = "Press, say “open the calculator”, press again. Nothing is opened." }) {
  const [stop, setStop] = useState(null);
  const [out, setOut] = useState({});
  const live = useRef(null);
  useEffect(() => () => { live.current?.(); }, []);
  const press = async () => {
    if (!stop) {
      setOut({});
      try { const s = await startRecording(() => {}); live.current = s; setStop(() => s); } catch { setOut({ error: "The microphone is blocked or missing." }); }
      return;
    }
    setStop(null); live.current = null; setOut({ note: "Working it out…" });
    try {
      const got = await stop(), r = got instanceof Blob ? await transcribe(got, listening) : got;
      if (r.error) throw new Error(r.error);
      if (!r.text) { setOut({ error: r.message || "No words were heard. Speak a little louder or closer." }); return; }
      setOut({ text: r.text, model: r.model });
      onHeard?.(r.text);
      onResult?.(r);
    } catch (e) { setOut({ error: e.message }); }
  };
  return (
    <div className="mictest">
      <button type="button" className="chip" onClick={press} aria-pressed={Boolean(stop)}>{stop ? "Done speaking" : name}</button>
      <small className="muted">{hint}</small>
      <div role="status">{out.note && <small>{out.note}</small>}{out.text && <p>I heard: <strong>“{out.text}”</strong>{out.model && <small className="muted"> · {out.model}</small>}</p>}</div>
      {out.error && <p className="err" role="alert">{out.error}</p>}
    </div>
  );
}
