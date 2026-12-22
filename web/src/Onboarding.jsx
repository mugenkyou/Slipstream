import { useEffect, useState } from "react";
import { useProfile } from "./AboutYou.jsx";
import ApiKeys from "./ApiKeys.jsx";
import { change } from "./Desktop.jsx";
import { NATIVE, api } from "./api.js";
import { MicTest, Pairing } from "./pages/Settings.jsx";
import { savePrefs, usePrefs } from "./theme.js";
import { Mascot, Modal, useApi } from "./ui.jsx";

const STEPS = ["welcome", "you", "connect", "voice", "devices", "privacy", "first"];
const TITLES = { welcome: "Meet Slipstream", you: "About you", connect: "Connect the thinking part", voice: "Talking to Slipstream",
  devices: "Your computer and phone", privacy: "Your privacy", first: "Try your first task" };

const CAN = [["Do things on your devices", "“Open the calculator”"], ["Find answers", "“What is in the news today?”"],
  ["Keep your day", "“Remind me in 10 minutes to stretch”"], ["Remember for you", "“Remember that my rent is due on the 5th”"]];
const GOALS = ["Doing things on my computer", "Finding answers", "Reminders and planning", "Remembering things", "Using my phone"];

// Only tasks that work in the current setup: without an AI service, chat reminders and web questions don't.
function firstTasks(connected) {
  const open = NATIVE ? "Open YouTube" : "Open the calculator";
  return connected
    ? [["Open something", open], ["Set a reminder", "Remind me in 10 minutes to stretch"], ["Catch up", "What is in the news today?"], ["See what it can do", "What can you do?"]]
    : [["Open something", open], ["Check your day", "What's due this week?"], ["See what it can do", "What can you do?"]];
}

// First run, for the web page, the phone and the Windows app. Every step can be skipped. The step is saved as you go, so
// closing Slipstream half way brings you back to the same place. Settings > About opens it again.
export default function Onboarding({ desktop, go }) {
  const [prefs, , loaded] = usePrefs();
  const [profile] = useProfile();
  const shell = Boolean(desktop?.shell);
  const [step, setStep] = useState(null);          // null = closed
  const [name, setName] = useState(null);          // null = not edited, show what is saved
  const [callMe, setCallMe] = useState(null);
  const [goals, setGoals] = useState([]);
  const [startup, setStartup] = useState(null);
  const [lan, setLan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const health = useApi("/health", { every: step ? 4000 : 0 });
  const config = useApi("/api/v1/config", { every: step === "voice" ? 4000 : 0 });
  const connected = health.data?.llm?.length > 0;

  useEffect(() => {
    const again = () => { setName(null); setCallMe(null); setStartup(null); setLan(null); setError(""); setStep("welcome"); };
    window.addEventListener("slipstream:onboard", again);
    return () => window.removeEventListener("slipstream:onboard", again);
  }, []);
  // In the Windows app the app's own flag decides. Elsewhere, someone who already has a name has been here before,
  // unless they stopped half way (a saved step).
  const first = desktop !== undefined && loaded && (shell ? !desktop.onboarded : Boolean(!prefs.onboarded && profile && (prefs.setup_step || !(profile.name || "").trim())));
  useEffect(() => { if (first) setStep((s) => s || (STEPS.includes(prefs.setup_step) ? prefs.setup_step : "welcome")); }, [first]); // eslint-disable-line
  if (!step) return null;

  const i = STEPS.indexOf(step);
  const finish = async () => {
    setStep(null);
    try {
      await savePrefs({ onboarded: true, setup_step: "" });
      if (shell) await change({ onboarded: true });
    } catch { /* offline: setup is offered again next time */ }
  };
  const goTo = async (to) => { await savePrefs({ setup_step: to }).catch(() => {}); setStep(to); };

  async function next() {
    setBusy(true); setError("");
    try {
      if (step === "you") {
        const values = {};
        if (name?.trim()) values.name = name.trim();
        if (callMe?.trim()) values.call_me = callMe.trim();
        // what they want help with goes into the profile (editable there), never over words they wrote themselves
        if (goals.length && !(profile?.about || "").trim()) values.about = `I mostly want help with: ${goals.join(", ").toLowerCase()}.`;
        if (Object.keys(values).length) {
          await api("/api/v1/profile", { method: "PUT", body: JSON.stringify(values) });
          window.dispatchEvent(new Event("slipstream:profile"));
        }
      }
      const to = STEPS[i + 1];
      await goTo(to);
      if (step === "devices" && shell) {
        // after the step is saved: changing phone access restarts the service and reloads this window
        if (startup !== null && desktop.autostart.supported) await change({ autostart: startup });
        if (lan !== null) await change({ lan });
      }
    } catch (e) { setError(`That didn’t save: ${e.message}`); }
    setBusy(false);
  }

  const tryTask = async (text) => {
    await finish();
    go("talk");
    window.dispatchEvent(new CustomEvent("slipstream:ask", { detail: text }));
  };
  const lanChoice = lan ?? Boolean(desktop?.lan_wanted ?? desktop?.lan);

  return (
    <Modal className="sheet onboard" label={TITLES[step]} onCancel={finish}>
      <div className="onprogress">
        <small>Step {i + 1} of {STEPS.length}</small>
        <div className="meter" aria-hidden="true"><i style={{ width: `${((i + 1) / STEPS.length) * 100}%` }} /></div>
      </div>
      <div className="onbody" key={step}>
        {step === "welcome" && <>
          <Mascot state="listening" size={104} />
          <h2>Meet Slipstream</h2>
          <p>A personal assistant that lives on your own computer and phone. You ask in everyday words, by typing or talking, in English, Hindi or Telugu.</p>
          <ul className="cando">{CAN.map(([what, say]) => <li key={what}><b>{what}</b><span>{say}</span></li>)}</ul>
          <p className="muted">It asks you before it sends a message or spends money.</p>
        </>}

        {step === "you" && <>
          <h2>Nice to meet you</h2>
          <p className="muted">Both questions are optional. You can change the answers later under your profile.</p>
          <div className="aboutform">
            <label><span>Your name</span><input value={name ?? profile?.name ?? ""} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="off" /></label>
            <label><span>What should I call you?</span><input value={callMe ?? profile?.call_me ?? ""} onChange={(e) => setCallMe(e.target.value)} maxLength={120} autoComplete="off" /></label>
          </div>
          <p className="onq" id="goalsq">What would you like help with?</p>
          <div className="chips" role="group" aria-labelledby="goalsq">
            {GOALS.map((g) => <button key={g} type="button" className={`chip ${goals.includes(g) ? "on" : ""}`} aria-pressed={goals.includes(g)}
              onClick={() => setGoals(goals.includes(g) ? goals.filter((x) => x !== g) : [...goals, g])}>{g}</button>)}
          </div>
        </>}

        {step === "connect" && <>
          <h2>Connect the thinking part</h2>
          <p>To answer questions and carry out longer tasks, Slipstream uses an AI service (such as Google Gemini or OpenAI) that understands your request and writes the reply.</p>
          {connected
            ? <p className="okline">✓ An AI service is already set up on this computer. There is nothing you need to do.</p>
            : <p className="muted">You connect it with an <b>API key</b>: a long password that the service gives your account. Creating one takes a few minutes, and the service may charge for use. <b>Without it</b>, Slipstream can still open apps and websites and keep reminders you add by hand.</p>}
          <ApiKeys only={["gemini", "openai", "openrouter"]} />
          <p className="muted">You can skip this and connect later in Settings &gt; AI and models.</p>
        </>}

        {step === "voice" && <>
          <h2>Talking to Slipstream</h2>
          <p>Press the microphone on the Talk screen, say your request, or “Hey {prefs.nickname}” at any time while it is on. It only listens after you press it.</p>
          <MicTest />
          {config.data?.voice_stt
            ? <p className="okline">✓ Speech is already set up.</p>
            : <>
              <p className="muted">Turning your speech into words needs a speech service. Without it, everything still works by typing.</p>
              <ApiKeys only={["sarvam"]} />
            </>}
        </>}

        {step === "devices" && <>
          <h2>Your computer and phone</h2>
          {shell ? <>
            {desktop.autostart.supported && <>
              <p className="onq" id="startq">Start Slipstream when you sign in to Windows?</p>
              <div className="chips" role="group" aria-labelledby="startq">
                {[[true, "Yes, start quietly"], [false, "No, I’ll open it myself"]].map(([v, l]) =>
                  <button key={l} type="button" className={`chip ${startup === v ? "on" : ""}`} aria-pressed={startup === v} onClick={() => setStartup(v)}>{l}</button>)}
              </div>
              <p className="muted">If it starts quietly, you’ll find it by the clock. Change this any time in Settings.</p>
            </>}
            <label className="switch"><input type="checkbox" checked={lanChoice} onChange={(e) => setLan(e.target.checked)} />
              <span>Let my Android phone connect<small>Devices on your Wi-Fi can then reach Slipstream on this computer. Leave it off on shared or public networks. Turning it on restarts Slipstream for a few seconds, and Windows may ask you to allow it.</small></span></label>
            <p className="muted">After that, the code to scan is in Settings &gt; Desktop and devices.</p>
          </> : NATIVE ? <p>You’re on your phone already, so there is nothing to connect.</p> : <>
            <p>A phone is optional. Connected phones share the same memory.</p>
            <Pairing />
          </>}
        </>}

        {step === "privacy" && <>
          <h2>Your privacy</h2>
          <ul className="plain">
            <li>Your chats, memory and keys are kept on the computer that runs Slipstream.</li>
            <li>A service you connect (AI, speech or search) receives only what a request needs.</li>
            <li>Sending a message or spending money waits for your Yes. You can switch this off for messages in Settings.</li>
            <li>Your location is never detected.</li>
          </ul>
        </>}

        {step === "first" && <>
          <Mascot state="done" size={80} />
          <h2>Try your first task</h2>
          <p className="muted">Pick one and Slipstream will do it now.</p>
          <div className="suggest">
            {firstTasks(connected).map(([kind, q]) => <button key={q} type="button" onClick={() => tryTask(q)}><b>{kind}</b><span>{q}</span></button>)}
          </div>
          {!connected && <p className="muted">Connect an AI service later to ask anything and set reminders by just saying them.</p>}
        </>}
      </div>
      {error && <p className="keymsg bad" role="alert">{error}</p>}
      <footer>
        <button type="button" className="chip" onClick={() => goTo(STEPS[i - 1])} disabled={i === 0 || busy}>Back</button>
        <button type="button" className="link" onClick={finish}>{step === "first" ? "I’ll explore by myself" : "Skip setup"}</button>
        {step !== "first" && <button type="button" className="chip primary" onClick={next} disabled={busy}>{step === "welcome" ? "Get started" : "Continue"}</button>}
      </footer>
    </Modal>
  );
}
