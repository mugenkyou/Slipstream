import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import Thread from "../Thread.jsx";
import { ApprovalCards, Progress, usePendingApprovals, useSuggestions } from "../Cards.jsx";
import { useProfile } from "../AboutYou.jsx";
import { Mascot, useApi } from "../ui.jsx";
import { activityBegin, activityEnd, useActivity } from "../activity.js";
import { api, NATIVE } from "../api.js";
import Chats from "../Chats.jsx";
import Target from "../Target.jsx";
import { micProblem } from "../mic.js";
import { openWake, wake } from "../wake.js";
import { trace } from "../trace.js";
import { isSpeaking, speak, startConversation, startRecording, stopSpeaking, transcribe } from "../voice.js";

const ACTIVE_TASKS = new Set(["CREATED", "PLANNING", "RUNNING", "SYNTHESIZING"]);
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const greeting = () => { const h = new Date().getHours(); return h < 5 ? "Still up" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : h < 21 ? "Good evening" : "Good night"; };
const MASCOT = { idle: "idle", listening: "listening", thinking: "thinking", speaking: "listening", needs: "paused", done: "done" };
// Each one is a real request sent through the same path as typing it. Without an AI service only the simple ones work.
const IDEAS = [["Work with my PC", "Open the calculator"], ["Research", "What is in the news today?"], ["Manage my day", "What's due this week?"],
  ["Ask my memory", "What do you know about me?"], ["Work with my phone", "Open YouTube on my phone"]];
const SIMPLE_IDEAS = [["Open an app", NATIVE ? "Open YouTube" : "Open the calculator"], ["My day", "What's due this week?"], ["Get help", "What can you do?"]];

// Web app | Slipstream bar: where voice and typing happen. The other surface mirrors the same session.
function ModeSwitch({ onMode }) {
  const [s, setS] = useState({ available: false, visible: false, busy: false, locked: false });
  const [error, setError] = useState("");
  const refresh = useCallback(async () => {
    try {
      const r = await api("/api/v1/slipstream");
      setS((p) => ({ ...p, ...r }));
      onMode(r.visible);
    } catch {
      /* offline */
    }
  }, [onMode]);
  useEffect(() => {
    if (NATIVE) return;
    refresh();
    const i = setInterval(refresh, 5000);
    return () => clearInterval(i);
  }, [refresh]);
  if (!s.available || NATIVE) return null;        // Slipstream bar lives on the laptop; the phone app has no such switch
  const locked = s.locked;
  const flip = async () => {
    if (locked) return;
    setS((p) => ({ ...p, busy: true }));
    setError("");
    try {
      const { visible } = await api("/api/v1/slipstream");      // the bar's own X may have been pressed since the last look
      const r = await api("/api/v1/slipstream", { method: "PUT", body: JSON.stringify({ visible: !visible }) });
      setS({ ...r, busy: false });
      onMode(r.visible);
    } catch (err) {
      setS((p) => ({ ...p, busy: false }));
      setError(err.message);
    }
  };
  return (
    <>
    <button className="mode" role="switch" aria-checked={s.visible} aria-pressed={s.visible} disabled={s.busy || locked} onClick={flip}
      title={locked ? "Finish the current call or recording first" : "Choose where you talk to Slipstream"}>
      <span className="web">Web app</span>
      <span className="slipstream">Slipstream bar</span>
    </button>
    {error && <p role="alert">{error}</p>}
    </>
  );
}

export default function Talk({ visible, go }) {
  const [state, setState] = useState({});
  const [shown, setShown] = useState([]);
  const suggestions = useSuggestions();
  const health = useApi("/health", { every: 10000 });
  const devices = useApi("/api/v1/devices", { every: 15000 });
  const noAI = Array.isArray(health.data?.llm) && !health.data.llm.length;
  const phoneOnline = Boolean(NATIVE) || Object.entries(devices.data?.devices || {}).some(([id, d]) => id === "phone" && d.online);
  const ideas = noAI ? SIMPLE_IDEAS : IDEAS.filter(([, q]) => phoneOnline || !q.endsWith("on my phone"));
  const [profile] = useProfile();
  const name = (profile?.call_me || profile?.name || "").trim();
  const [mood, setMood] = useState("idle");
  const [status, setStatus] = useState("Ready");
  const [text, setText] = useState("");
  const [rec, setRec] = useState(null);
  const level = useRef(0);
  const endRef = useRef(null);
  const convoRef = useRef(null);
  const innerRef = useRef(null);
  const stick = useRef(true);                    // stay on the newest message unless the reader scrolled up on purpose
  const busy = useRef(false);
  const reqId = useRef(0);
  const convoOn = useRef(false);
  const lastExchange = useRef(0);                 // when Slipstream last answered
  const saidYes = useRef(false);
  const mic = useRef(null);                       // the open conversation, while there is one
  const awakeUntil = useRef(0);                   // until then a sentence needs no wake phrase
  const micStart = useRef(0);
  const micOpening = useRef(false);
  const [slipstreamMode, setSlipstreamMode] = useState(false);
  const slipstreamOwnsMic = useRef(false);
  const onMode = useCallback((visible) => {
    slipstreamOwnsMic.current = Boolean(visible) && !NATIVE;
    setSlipstreamMode(slipstreamOwnsMic.current);
  }, []);

  const [working, setWorking] = useState(false);
  const pending = usePendingApprovals(state?.approvals || []).length > 0;
  const lastUser = shown.map((m) => m.role).lastIndexOf("user");

  const syncTurns = useCallback(async () => {
    const { turns } = await api("/api/v1/session/turns");
    setShown(turns.map((turn) => ({ id: turn.seq, role: turn.role, content: turn.text })));
  }, []);
  useEffect(() => {
    const refresh = () => { if (!busy.current) syncTurns().catch(() => {}); };
    window.addEventListener("slipstream:chat", refresh);
    refresh();
    const timer = setInterval(refresh, 2500);
    return () => { clearInterval(timer); window.removeEventListener("slipstream:chat", refresh); };
  }, [syncTurns]);

  const feed = useActivity();
  useEffect(() => {
    if (!slipstreamMode) return;
    convoOn.current = false;
    stopSpeaking();
    if (rec?.conversation) { void rec(false); setRec(null); }
  }, [slipstreamMode, rec]);

  const feedSize = feed.steps.length + feed.agents.length + feed.approvals.length;
  const pin = useCallback((smooth) => {
    const el = convoRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, []);
  useEffect(() => { if (stick.current) pin(true); }, [shown.length, pin]);        // a new message: glide down to it
  useEffect(() => {
    // Steps appearing, finishing and folding away change the height. Re-pin to the bottom at once (no animation, so no
    // up-and-down), but only while the reader is at the bottom; scrolling up to read stays put.
    const inner = innerRef.current;
    if (!inner || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(() => { if (stick.current) pin(false); });
    ro.observe(inner);
    return () => ro.disconnect();
  }, [pin]);
  const onConvoScroll = (e) => {
    const el = e.currentTarget;
    stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 160;
  };

  const send = async (t, byVoice = false, language) => {
    const v = (t ?? text).trim();
    if (!v) return;
    stopSpeaking();                              // a new request cuts off the old answer
    const id = ++reqId.current;                  // a new request is always accepted; the screen follows the newest one
    stick.current = true;                        // sending always jumps to the bottom
    setShown((list) => [...list, { id: "pending-" + id, role: "user", content: v }]);   // show what you sent at once; the real turn replaces it on the next sync
    busy.current = true;
    setWorking(true);
    activityBegin();                  // live steps + approvals for this request, polled while the request runs
    setText("");
    setMood("thinking");
    setStatus("Working…");
    setState({});
    try {
      let task = await api("/api/v1/tasks", { method: "POST",
        body: JSON.stringify({ instruction: v, source: byVoice ? "voice" : "text", language }) });
      await syncTurns();
      const deadline = Date.now() + 12 * 60 * 1000;
      while (ACTIVE_TASKS.has(task.status) && Date.now() < deadline) {
        if (id !== reqId.current) return;        // superseded: it keeps running in the backend
        task = await api("/api/v1/tasks/" + encodeURIComponent(task.id));
        const approvals = (task.approvals || []).filter((item) => item.status === "pending");
        setState({
          task, approvals, artifacts: task.artifacts,
          agents: (task.agents || []).map((item) => ({
            ...item, operation: item.current_operation, summary: item.output?.summary,
          })),
        });
        setMood(approvals.length ? "needs" : "thinking");
        setStatus(approvals.length ? "Waiting for your OK" : "Working…");
        if (ACTIVE_TASKS.has(task.status)) await delay(800);
      }
      await syncTurns();
      if (id !== reqId.current) return;
      const reply = task.result?.spoken || task.error;
      if (byVoice && !slipstreamOwnsMic.current && reply && task.source !== "background") {
        setMood("speaking");
        setStatus("Speaking…");
        const audio = await new Promise((resolve) => speak(reply, (l) => (level.current = l), resolve, task.language || language));
        if (audio === false && id === reqId.current) { setMood("done"); setStatus("Audio unavailable"); return; }
      }
      if (id !== reqId.current) return;
      lastExchange.current = Date.now();
      setMood(convoOn.current ? "listening" : "done");
      const outcome = { partial: "Partly done", unconfirmed: "Unconfirmed", failed: "Failed", cancelled: "Stopped" };
      setStatus(task.status === "CANCELLED" ? "Stopped" : outcome[task.result?.outcome] || task.error || (task.status === "WAITING_DEVICE" ? "Queued for the device" :
        ACTIVE_TASKS.has(task.status) ? "See progress in Activity" : "Done"));
    } catch (e) {
      setMood("idle");
      setStatus("Slipstream couldn’t finish the request — " + e.message);
    } finally {
      if (id === reqId.current) {
        busy.current = false;
        setWorking(false);
        activityEnd();
      }
    }
  };

  const sendRef = useRef(send);                  // the last step of setup hands its chosen task here
  sendRef.current = send;
  useEffect(() => {
    const ask = (e) => sendRef.current(e.detail);
    window.addEventListener("slipstream:ask", ask);
    return () => window.removeEventListener("slipstream:ask", ask);
  }, []);

  // An open mic only waits for its name (checked on the computer that runs Slipstream). For a few seconds after the
  // phrase alone, or after you press the mic, the next sentence is the request; then the phrase is needed again.
  const openWindow = () => { awakeUntil.current = performance.now() + wake.window_s * 1000; };
  const waiting = () => {
    if (!convoOn.current || busy.current) return;
    if (!wake.hands_free) { void Promise.resolve(toggleRef.current?.()).then(() => setStatus("Tap the mic to talk")); return; }     // nothing here can listen for the phrase
    setMood("listening");
    setStatus(performance.now() > awakeUntil.current ? `Say “${wake.phrase}”` : "Listening…");
  };
  const heard = async (blob, at) => {
    const open = at <= awakeUntil.current;       // judged by when you started talking
    if (!open && !wake.hands_free) { waiting(); return; }
    if (open) { setMood("thinking"); setStatus("Understanding…"); }
    try {
      trace("stt.request", { bytes: blob.size, open });
      const t0 = performance.now();
      const j = await transcribe(blob, open ? "open" : "idle");
      trace("stt.result", { ms: Math.round(performance.now() - t0), chars: (j.text || "").length, lang: j.language_code, wake: j.wake });
      if (j.error) throw new Error(j.error);
      if (!convoOn.current && !open) return;
      if (j.wake === "ignored") { waiting(); return; }          // room talk: not answered and not saved
      if (j.wake === "unavailable") { wake.hands_free = false; waiting(); setStatus(j.message); return; }
      if (j.wake === "stop") {                   // a bare "stop" counts only while there is something to stop
        if (!j.addressed && !busy.current && !isSpeaking()) return;
        awakeUntil.current = 0;
        stopSpeaking();
        await api("/api/v1/stop", { method: "POST" });
        setMood("idle");
        setStatus("Stopped");
        return;
      }
      if (j.wake === "unsure") {                 // the words cannot be trusted: nothing is done with them
        setMood("listening");
        setStatus("Didn't catch that. Say it again?");
        await new Promise((resolve) => speak("I didn't catch that clearly. Please say it again.", (l) => (level.current = l), resolve, "en-IN"));
        openWindow();
        return;
      }
      if (j.wake === "listen") {
        openWindow();
        saidYes.current = true;
        setMood("listening");
        setStatus("Yes?");
        await new Promise((resolve) => speak("Yes?", (l) => (level.current = l), resolve, "en-IN"));
        if (awakeUntil.current) openWindow();    // counted from the end of "Yes?"
        return;
      }
      if (saidYes.current && /^\W*yes\W*$/i.test(j.text || "")) { waiting(); return; }      // our own "Yes?" came back through the microphone
      saidYes.current = false;
      if (j.text && !slipstreamOwnsMic.current) { awakeUntil.current = 0; await send(j.text, true, j.language_code); }
    } catch (e) {
      trace("stt.error", { message: e.message });
      setStatus("Couldn't hear that — " + e.message);
      return;
    }
    waiting();
  };

  const toggleRef = useRef(null);
  const toggleMic = async () => {
    if (slipstreamOwnsMic.current) { setStatus("The Slipstream bar has the microphone. Choose Web app at the top to talk here."); return; }
    if (micOpening.current) return;              // the mic works while a request runs; speaking replaces it
    if (rec?.conversation && isSpeaking()) { stopSpeaking(); return; }     // tap while it talks: just stop talking, keep listening
    stopSpeaking();                              // pressing the mic while it talks interrupts it
    micOpening.current = true;
    try {
      if (rec?.conversation) {                     // tap again: turn the mic off
        const stop = rec;
        setRec(null);
        convoOn.current = false;
        await stop();
        level.current = 0;
        setMood("idle");
        setStatus("Mic off");
        return;
      }
      if (!rec) {                                  // browsers AND the phone app: hands-free conversation
        try {
          const stop = await startConversation({
            onLevel: (l) => (level.current = l),
            onHeard: () => { if (!busy.current) setStatus("Hearing you…"); },
            onUtterance: heard,
            onIdle: (why) => { if (convoOn.current) { setStatus(why === "hidden" ? "Mic off while the app is in the background" : "Mic off after a quiet minute"); toggleRef.current?.(); } },
          });
          if (slipstreamOwnsMic.current) { await stop(false); return; }
          convoOn.current = true;
          mic.current = stop;
          micStart.current = Date.now();
          await openWake();
          openWindow();
          setRec(() => stop);
          setMood("listening");
          setStatus("Listening…");
          return;
        } catch (e) {
          trace("mic.error", { name: e.name, message: e.message });
          if (!NATIVE) { setStatus(micProblem(e)); return; }
          // the phone app: if the web mic is unavailable, fall back to the app's own tap-to-talk microphone below
        }
      }
      if (rec) {
        const stop = rec;
        setRec(null);
        level.current = 0;
        setMood("thinking");
        setStatus("Understanding…");
        try {
          const got = await stop();
          const j = got instanceof Blob ? await transcribe(got) : got;      // the phone app returns the transcript itself
          if (j.error) throw new Error(j.error);
          if (j.text) await send(j.text, true, j.language_code);
          else {
            setMood("idle");
            setStatus("Didn't catch that");
          }
        } catch (e) {
          setMood("idle");
          setStatus("Couldn't hear that — " + e.message);
        }
        return;
      }
      try {
        const stop = await startRecording((l) => (level.current = l));
        setRec(() => stop);
        setMood("listening");
        setStatus("Listening…");
      } catch (e) {
        setStatus(micProblem(e));
      }
    } finally {
      micOpening.current = false;
    }
  };

  toggleRef.current = toggleMic;
  useEffect(() => {                                // the mic never stays open for talk that is not meant for Slipstream
    const t = setInterval(() => {
      const quiet = convoOn.current && !busy.current && !isSpeaking() && !mic.current?.hearing();
      if (quiet && performance.now() > awakeUntil.current) {                // the window closed: the phrase is needed again
        if (wake.hands_free) setStatus((s) => (s === "Listening…" || s === "Yes?" ? `Say “${wake.phrase}”` : s));
        else waiting();
      }
      if (convoOn.current && !busy.current && Date.now() - Math.max(lastExchange.current, micStart.current) > 120000) {
        setStatus("Mic off: nobody spoke to Slipstream for 2 minutes");
        toggleRef.current?.();
      }
    }, 2000);
    return () => clearInterval(t);
  }, []);

  return (
    <main style={{ display: visible ? "flex" : "none" }}>
      <div className="talkbar">
        <Chats onChange={() => syncTurns().catch(() => {})} />
        <div className="talkctl">
          <Target />
          <ModeSwitch onMode={onMode} />
        </div>
      </div>
      <div className={`convo ${pending ? "blocked" : ""}`} ref={convoRef} onScroll={onConvoScroll}>
       <div className="convo-in" ref={innerRef}>
        {noAI && (
          <div className="notice" role="status">
            <span><b>Slipstream can do simple things right now.</b> Connect an AI service to ask questions and hand it longer tasks.</span>
            <button type="button" className="chip primary" onClick={() => go("settings/ai")}>Connect</button>
          </div>
        )}
        {health.error && <div className="notice bad" role="alert"><span>Slipstream isn’t responding. Check that it is running; this page reconnects by itself.</span></div>}
        {!shown.length && (
          <div className="welcome">
            <Mascot state={MASCOT[mood]} size={124} />
            <h2>{greeting()}{name ? `, ${name}` : ""}.</h2>
            <p>Type below, tap the mic to talk, or pick one:</p>
            {!noAI && suggestions.some((q) => q.startsWith("Do")) && <div className="chips">{suggestions.filter((q) => q.startsWith("Do")).map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}</div>}
            <div className="suggest">
              {ideas.map(([kind, q]) => <button key={q} type="button" onClick={() => send(q)}><b>{kind}</b><span>{q}</span></button>)}
            </div>
          </div>
        )}
        {shown.map((m, i) => (
          <Fragment key={m.id}>
            <div className={`msg ${m.role}`}>
              <b>{m.role === "user" ? "You" : "Slipstream"}</b>
              <span>{m.content}</span>
            </div>
            {i === lastUser && !working && <Progress thinking={false} />}
          </Fragment>
        ))}
        {(lastUser < 0 || working) && <Progress thinking={working} />}
        <ApprovalCards state={state} />
        <div ref={endRef} />
       </div>
      </div>
      <div className="dock">
      {!rec && (shown.length > 0 || status !== "Ready") && (
        <div className="assist" role="status">
          <Mascot state={MASCOT[mood]} size={28} /><span>{status}</span>
          {working && <button type="button" onClick={() => { stopSpeaking(); api("/api/v1/stop", { method: "POST" }).catch((e) => setStatus("Couldn't stop: " + e.message)); }}>■ Stop</button>}
        </div>
      )}
      {rec ? (
        <section className="voicesheet" aria-label="Voice mode" aria-live="polite">
          <Thread mood={mood} levelRef={level} />
          <div className="state">{status}</div>
          <button type="button" className="voiceclose" onClick={toggleMic} aria-label="Stop listening">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </section>
      ) : null}
      <form className={`composer ${rec ? "hidden" : ""}`} onSubmit={(e) => { e.preventDefault(); send(); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask Slipstream anything…" aria-label="Message" />
        <button type="submit" className="go" aria-label="Send" disabled={!text.trim()}>→</button>
        <button type="button" className="mic" onClick={toggleMic} aria-label="Microphone"
          aria-pressed={Boolean(rec)}>
          <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="9" y="3" width="6" height="12" rx="3" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3m-3 0h6" />
          </svg>
        </button>
      </form>
      </div>
    </main>
  );
}
