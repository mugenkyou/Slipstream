import { useEffect, useRef, useState } from "react";
import { NATIVE, api } from "./api.js";
import { inputs, openMic } from "./mic.js";
import { savePrefs, usePrefs } from "./theme.js";
import { Card, Status, useApi } from "./ui.jsx";
import { startRecording, transcribe } from "./voice.js";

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
  const Frame = setup ? "div" : Card, frame = setup ? { className: "enginelist" } : { title: "Speech recognition", aside: <small className="muted">This PC</small> };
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
export function SpeechTest({ onHeard, hint = "Press, say “open the calculator”, press again. Nothing is opened." }) {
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
      const got = await stop(), r = got instanceof Blob ? await transcribe(got) : got;
      if (r.error) throw new Error(r.error);
      if (!r.text) { setOut({ error: r.message || "No words were heard. Speak a little louder or closer." }); return; }
      setOut({ text: r.text, model: r.model });
      onHeard?.(r.text);
    } catch (e) { setOut({ error: e.message }); }
  };
  return (
    <div className="mictest">
      <button type="button" className="chip" onClick={press} aria-pressed={Boolean(stop)}>{stop ? "Done speaking" : "Test speech recognition"}</button>
      <small className="muted">{hint}</small>
      <div role="status">{out.note && <small>{out.note}</small>}{out.text && <p>I heard: <strong>“{out.text}”</strong>{out.model && <small className="muted"> · {out.model}</small>}</p>}</div>
      {out.error && <p className="err" role="alert">{out.error}</p>}
    </div>
  );
}
