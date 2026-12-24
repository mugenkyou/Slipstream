import { useEffect, useState } from "react";
import { AvatarPicker, Avatar, useProfile } from "./AboutYou.jsx";
import ApiKeys from "./ApiKeys.jsx";
import { change } from "./Desktop.jsx";
import { ApprovalPick, LanguagePick, Permissions, PhonePermissions, phoneAllows } from "./Personal.jsx";
import { NATIVE, NEW_CLIENT, api, store } from "./api.js";
import { Pairing } from "./pages/Devices.jsx";
import { savePrefs, usePrefs } from "./theme.js";
import { Mascot, Modal, Status, useApi } from "./ui.jsx";
import { MicTest, Recognition, SpeechTest, VoiceOffer, WakeWords, installVoice } from "./VoiceSetup.jsx";

// The phone asks only about itself: the assistant, its keys and its engines were set up on the computer.
const PHONE_STEPS = ["welcome", "you", "allow", "speak", "ready"];
const PC_STEPS = ["welcome", "you", "approval", "voice", "connect", "devices", "ready"];
const RETIRED = { privacy: "devices", first: "ready" };         // steps saved by an earlier version
const TITLES = { welcome: "Welcome to Slipstream", you: "Your profile", approval: "Message approval", voice: "Voice", connect: "The thinking part", devices: "Permissions",
  allow: "Permissions", speak: "Try your voice", ready: "Slipstream is ready" };
const CAN = [["Understands your voice", "“Pilot, what is due this week?”"], ["Works with your apps", "“Open the calculator”"],
  ["Sees the screen when you ask", "A blue light shows while it looks"], ["Does things on your computer", "It asks before it sends or spends"], ["Connects with your phone", "Same assistant, same memory"]];

// This phone's own place in setup. It lives on the phone, so finishing on the computer does not skip it and the other way round.
// A phone that was used before (or already has its permissions) is never asked.
if (NATIVE && NEW_CLIENT && phoneAllows()?.microphone !== "granted") store("setup", "welcome");
const phoneStep = () => (NATIVE && store("setup")) || "";

// Only tasks that work in the current setup: without an AI service, chat reminders and web questions don't.
function firstTasks(connected) {
  const open = NATIVE ? "Open YouTube" : "Open the calculator";
  return connected ? [["Open something", open], ["Set a reminder", "Remind me in 10 minutes to stretch"]]
    : [["Open something", open], ["Check your day", "What's due this week?"]];
}

function Row({ name, state, tone, children }) {
  return <div className="perm"><div><strong>{name}</strong>{children && <small>{children}</small>}</div><Status tone={tone}>{state}</Status></div>;
}

// Everything here is read when the step opens, so it says what is true and not what was clicked.
function Summary({ desktop, connected }) {
  const [profile] = useProfile();
  const [prefs] = usePrefs();
  const engines = useApi("/api/v1/speech/engines", { every: 3000 }).data;
  const allowed = useApi("/api/v1/desktop/permissions", { every: 3000 }).data;
  const devices = useApi("/api/v1/devices", { every: 5000 }).data;
  const config = useApi("/api/v1/config").data;
  const name = (profile?.call_me || profile?.name || "").trim();
  const speech = engines?.effective, engine = engines?.engines.find((e) => e.id === speech)?.name;
  const phone = phoneAllows(), mic = phone ? phone.microphone : allowed?.permissions.find((p) => p.id === "microphone")?.state;
  const heard = Boolean(speech || (!engines && (config?.voice_stt || config?.voice_local)));
  return (
    <div className="permlist">
      <Row name="Profile" tone={name ? "on" : ""} state={name ? "Created" : "Skipped"}>{name && `Slipstream calls you ${name}.`}</Row>
      <Row name="Voice" tone={heard ? "on" : ""} state={heard ? "Ready" : engines?.job.running ? "Downloading" : "Not set up"}>
        {!heard && engines?.job.running ? "Slipstream starts to listen when the download is done." : engine ? `${engine}, on this PC.` : speech === "cloud" || (heard && config?.voice_stt) ? "Your speech service, online." : heard ? "Your computer turns speech into text." : "You can type everything instead."}</Row>
      <Row name="AI service" tone={connected ? "on" : ""} state={connected ? "Connected" : "Not connected"}>{!connected && "Opening apps and sites still works."}</Row>
      <Row name="Microphone" tone={mic === "allowed" || mic === "granted" ? "on" : mic === "blocked" ? "bad" : ""}
        state={mic === "allowed" || mic === "granted" ? "Allowed" : mic === "blocked" ? "Blocked" : mic === "ask" ? "Not allowed yet" : "Can’t be read here"} />
      <Row name="Message approval" tone={prefs.approve_messages ? "on" : ""} state={prefs.approve_messages ? "On" : "Off"}>{prefs.approve_messages ? "Slipstream asks before it sends a message." : "Messages go out without asking you."}</Row>
      {NATIVE ? <Row name="Computer" tone="on" state="Connected">This phone is talking to it now.</Row>
        : <Row name="Phone" tone={devices?.devices?.phone?.online ? "on" : ""} state={devices?.devices?.phone?.online ? "Connected" : "Not connected"}>
          {devices?.devices?.phone?.online ? devices.devices.phone.name : desktop?.shell && !desktop.lan ? "Phone access is off." : "Connect one any time under Devices."}</Row>}
      {!NATIVE && heard && <p className="muted">Say “{prefs.nickname}”{prefs.wake_slipstream !== false && " or “Slipstream”"}, then what you want.</p>}
    </div>
  );
}

// First run, for the web page, the phone and the Windows app. Every step can be skipped. The step is saved as you go, so
// closing Slipstream half way brings you back to the same place. Settings > About opens it again.
export default function Onboarding({ desktop, go }) {
  const STEPS = NATIVE ? PHONE_STEPS : PC_STEPS;
  const [prefs, , loaded] = usePrefs();
  const [profile] = useProfile();
  const shell = Boolean(desktop?.shell);
  const [step, setStep] = useState(null);          // null = closed
  const [draft, setDraft] = useState({});          // only what was edited; the rest shows what is saved
  const [approve, setApprove] = useState(null);    // null: not touched, so what is saved stays (on, unless they switched it off before)
  const [model, setModel] = useState(true);        // download the voice model with Continue
  const [names, setNames] = useState({});          // the wake words typed but not saved yet
  const [startup, setStartup] = useState(null);
  const [lan, setLan] = useState(null);
  const [heard, setHeard] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const health = useApi("/health", { every: step ? 4000 : 0 });
  const connected = health.data?.llm?.length > 0;

  useEffect(() => {
    const again = () => { setDraft({}); setApprove(null); setStartup(null); setLan(null); setHeard(""); setError(""); setStep("welcome"); };
    window.addEventListener("slipstream:onboard", again);
    return () => window.removeEventListener("slipstream:onboard", again);
  }, []);
  // In the Windows app the app's own flag decides, on a phone the phone's. Elsewhere, someone who already has a name has been
  // here before, unless they stopped half way (a saved step).
  const first = NATIVE ? Boolean(phoneStep())
    : desktop !== undefined && loaded && (shell ? !desktop.onboarded : Boolean(!prefs.onboarded && profile && (prefs.setup_step || !(profile.name || "").trim())));
  useEffect(() => {
    if (!first) return;
    const saved = NATIVE ? phoneStep() : prefs.setup_step, at = RETIRED[saved] || saved;
    setStep((s) => s || (STEPS.includes(at) ? at : "welcome"));
  }, [first]); // eslint-disable-line
  if (!step) return null;

  const i = STEPS.indexOf(step), last = i === STEPS.length - 1;
  const finish = async () => {
    setStep(null);
    if (NATIVE) { store("setup", ""); return; }
    try {
      await savePrefs({ onboarded: true, setup_step: "" });
      if (shell) await change({ onboarded: true });
    } catch { /* offline: setup is offered again next time */ }
  };
  const goTo = async (to) => {
    if (NATIVE) store("setup", to); else await savePrefs({ setup_step: to }).catch(() => {});
    setError(""); setStep(to);
  };

  async function next() {
    setBusy(true); setError("");
    try {
      if (step === "you") {
        const values = Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, v.trim()]).filter(([k, v]) => v !== (profile?.[k] || "")));
        if (Object.keys(values).length) {
          await api("/api/v1/profile", { method: "PUT", body: JSON.stringify(values) });
          window.dispatchEvent(new Event("slipstream:profile"));
        }
      }
      if (step === "approval" && approve !== null) await savePrefs({ approve_messages: approve });
      if (step === "voice" && Object.keys(names).length) await savePrefs(names);
      if (step === "voice" && model) await installVoice();
      await goTo(STEPS[i + 1]);
      if (step === "devices" && shell) {
        // after the step is saved: changing phone access restarts the service and reloads this window
        if (startup !== null && desktop.autostart.supported) await change({ autostart: startup });
        if (lan !== null && lan !== Boolean(desktop.lan)) await change({ lan });
      }
    } catch (e) { setError(`That didn’t save: ${e.message}`); }
    setBusy(false);
  }

  const run = async (text) => {
    await finish();
    go("talk");
    window.dispatchEvent(new CustomEvent("slipstream:ask", { detail: text }));
  };
  const lanChoice = lan ?? Boolean(desktop?.lan_wanted ?? desktop?.lan);
  const field = (key, label, hint) => (
    <label><span>{label}</span><input value={draft[key] ?? profile?.[key] ?? ""} placeholder={hint} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} maxLength={120} autoComplete="off" /></label>);

  return (
    <Modal className="sheet onboard" label={TITLES[step]} onCancel={finish}>
      <div className="onprogress">
        <small>Step {i + 1} of {STEPS.length}</small>
        <div className="meter" aria-hidden="true"><i style={{ width: `${((i + 1) / STEPS.length) * 100}%` }} /></div>
      </div>
      <div className="onbody" key={step}>
        {step === "welcome" && <>
          <Mascot state="listening" size={96} />
          <h2>Welcome to Slipstream</h2>
          <p>{NATIVE ? "Your phone is connected to your computer. Three quick things and you can talk to it." : "Your computer, your assistant. Let’s make it yours."}</p>
          {!NATIVE && <ul className="cando">{CAN.map(([what, say]) => <li key={what}><b>{what}</b><span>{say.replace("Pilot", prefs.nickname || "Pilot")}</span></li>)}</ul>}
          <p className="muted">It asks before it sends a message or spends money. Your location is never detected.</p>
        </>}

        {step === "you" && <>
          <Avatar big />
          <h2>{profile?.name && NATIVE ? `Hello ${profile.call_me || profile.name}` : "Nice to meet you"}</h2>
          <p className="muted">All optional, shared by your devices, and easy to change later under your profile.</p>
          <AvatarPicker />
          <div className="aboutform">
            {field("name", "Your name")}
            {field("call_me", "What should I call you?")}
            {field("pronouns", "Your pronouns (optional)", "she/her, he/him, they/them")}
          </div>
          <div className="onpicks"><LanguagePick /></div>
        </>}

        {step === "approval" && <>
          <h2>Should Slipstream ask before it sends?</h2>
          <p className="muted">Approval is on unless you turn it off here. You can change it any time under Settings &gt; Message approval.</p>
          <ApprovalPick value={approve ?? prefs.approve_messages} onPick={setApprove} disabled={!loaded} />
        </>}

        {step === "voice" && <>
          <h2>Talk to Slipstream</h2>
          <p>Call it by name and say what you want. For that, Slipstream needs a voice model on this PC.</p>
          <VoiceOffer value={model} onPick={setModel} />
          <WakeWords onDraft={setNames} />
          {(prefs.language === "hi" || prefs.language === "te") && <p className="notice">The engines on this PC only know English. For {prefs.language === "hi" ? "Hindi" : "Telugu"}, connect the speech service below and choose it.</p>}
          <p className="notice">Tip: add a Sarvam key to hear answers read out loud. To speak Telugu or Hindi too, also press “Use the speech service” under “Other speech engines” below. You can do both later in Settings.</p>
          <details className="more" open={prefs.language === "hi" || prefs.language === "te"}><summary>Connect a speech service (Telugu, Hindi and English)</summary><ApiKeys only={["sarvam"]} /></details>
          <details className="more"><summary>Other speech engines</summary><Recognition setup /></details>
          <div className="onpicks"><MicTest /><SpeechTest /></div>
        </>}

        {step === "connect" && <>
          <h2>Connect the thinking part</h2>
          <p>To answer questions and carry out longer tasks, Slipstream uses an AI service. This is separate from speech: with a speech engine on this PC your voice stays here, but the text of a request still goes to the AI service you connect.</p>
          {connected
            ? <p className="okline">✓ An AI service is already set up on this computer. There is nothing you need to do.</p>
            : <p className="muted">You connect it with an <b>API key</b>: a long password that the service gives your account. Creating one takes a few minutes, and the service may charge for use. <b>Without it</b>, Slipstream can still open apps and websites and keep reminders you add by hand.</p>}
          <ApiKeys only={["gemini", "openai", "openrouter"]} />
          <p className="muted">Models, other services and your own model server are in Settings &gt; AI and models.</p>
        </>}

        {step === "devices" && <>
          <h2>Permissions</h2>
          <p className="muted">Nothing is switched on without you. These are read from Windows and Slipstream right now.</p>
          <Permissions />
          {shell ? <>
            <label className="switch"><input type="checkbox" checked={lanChoice} onChange={(e) => setLan(e.target.checked)} />
              <span>Let my Android phone connect<small>Devices on your Wi-Fi can then reach Slipstream on this computer. Leave it off on shared or public networks. Changing it restarts Slipstream for a few seconds, and Windows may ask you to allow it. The code to scan is then under Devices.</small></span></label>
            {desktop.autostart.supported && <label className="switch"><input type="checkbox" checked={startup ?? Boolean(desktop.autostart.enabled)} onChange={(e) => setStartup(e.target.checked)} />
              <span>Start Slipstream when I sign in to Windows<small>It starts quietly, by the clock.</small></span></label>}
          </> : <Pairing />}
        </>}

        {step === "allow" && <>
          <h2>What this phone allows</h2>
          <p className="muted">Android asks you each time. You can say no and still type.</p>
          <PhonePermissions basic />
        </>}

        {step === "speak" && <>
          <h2>Try your voice</h2>
          <p>Say something you want done, for example “open YouTube”.</p>
          <SpeechTest hint="Press, speak, then press again. You choose whether it is done." onHeard={setHeard} />
          {heard && <button type="button" className="chip primary" onClick={() => run(heard)}>Do it: “{heard}”</button>}
        </>}

        {step === "ready" && <>
          <Mascot state="done" size={72} />
          <h2>Slipstream is ready</h2>
          <Summary desktop={desktop} connected={connected} />
          <p className="onq">Or start with one of these</p>
          <div className="suggest">
            {firstTasks(connected).map(([kind, q]) => <button key={q} type="button" onClick={() => run(q)}><b>{kind}</b><span>{q}</span></button>)}
          </div>
        </>}
      </div>
      {error && <p className="keymsg bad" role="alert">{error}</p>}
      <footer>
        <button type="button" className="chip" onClick={() => goTo(STEPS[i - 1])} disabled={i === 0 || busy}>Back</button>
        {!last && <button type="button" className="link" onClick={finish}>Skip setup</button>}
        <button type="button" className="chip primary" onClick={last ? () => { finish(); go("talk"); } : next} disabled={busy}>{last ? "Open Slipstream" : step === "welcome" ? "Get Started" : "Continue"}</button>
      </footer>
    </Modal>
  );
}
