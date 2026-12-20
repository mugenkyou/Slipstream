import { useEffect, useState } from "react";
import { Avatar, FIELDS, Form, useProfile } from "./AboutYou.jsx";
import ApiKeys from "./ApiKeys.jsx";
import { NATIVE } from "./api.js";
import { MicTest, Pairing } from "./pages/Settings.jsx";
import { savePrefs, usePrefs } from "./theme.js";
import { Mascot, useApi } from "./ui.jsx";

const STEPS = ["Welcome", "You", "AI", "Voice", "Devices", "Privacy", "Ready"];

function Ready() {
  const health = useApi("/health");
  const devices = useApi("/api/v1/devices");
  const [profile] = useProfile();
  const h = health.data;
  const online = Object.values(devices.data?.devices || {}).filter((d) => d.online).length;
  const rows = [["Your profile", Boolean(profile?.name)], ["AI provider", h?.llm?.length > 0], ["Voice", Boolean(h?.voice)], ["A connected device", online > 0]];
  return (
    <>
      <Mascot state="done" size={88} />
      <h2>{profile?.call_me || profile?.name ? `Welcome, ${profile.call_me || profile.name}.` : "You’re ready."}</h2>
      {rows.map(([name, ok]) => <div className="health" key={name}><i className={ok ? "up" : ""} /><span>{name}</span><small>{ok ? "set up" : "optional, not set up"}</small></div>)}
      <p className="muted">PC commands such as “open the calculator” work without any key.</p>
    </>
  );
}

// First run: every step can be skipped, nothing is required. Settings > About opens it again.
export default function Onboarding() {
  const [prefs, , loaded] = usePrefs();
  const [profile] = useProfile();
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  useEffect(() => {
    const again = () => { setStep(0); setOpen(true); };
    window.addEventListener("slipstream:onboard", again);
    return () => window.removeEventListener("slipstream:onboard", again);
  }, []);
  // Someone who already has a name has been here before. Once open, saving the name must not close it.
  const first = Boolean(loaded && !prefs.onboarded && profile && !(profile.name || "").trim());
  useEffect(() => { if (first) setOpen(true); }, [first]);
  if (!open) return null;

  const close = () => { setOpen(false); savePrefs({ onboarded: true }).catch(() => {}); };
  const next = () => (step === STEPS.length - 1 ? close() : setStep(step + 1));
  return (
    <div className="modal-scrim">
      <section className="sheet onboard" role="dialog" aria-modal="true" aria-label="Set up Slipstream">
        <ol className="steps" aria-label="Progress">{STEPS.map((s, i) => <li key={s} className={i <= step ? "on" : ""} aria-current={i === step ? "step" : undefined}><span>{s}</span></li>)}</ol>
        <div className="onbody" key={step}>
          {step === 0 && <><Mascot state="listening" size={128} /><h2>Meet Slipstream</h2><p>One private agent on your PC and phone. It opens things, finds answers, keeps reminders and remembers what you tell it, and it asks before it sends a message or spends money.</p></>}
          {step === 1 && <><h2>Your profile</h2><Avatar big /><Form initial={profile} fields={FIELDS.slice(0, 2)} submitLabel="Save and continue" onSaved={next} /></>}
          {step === 2 && <><h2>An AI provider</h2><p className="muted">With one, Slipstream can answer questions and use its tools. You can add it later in Settings.</p><ApiKeys /></>}
          {step === 3 && <><h2>Voice</h2><p>Tap the microphone on Talk and say “Hey Friday”, then your request.</p><MicTest /><p className="muted">Speech recognition needs a speech provider key.</p></>}
          {step === 4 && <><h2>Your devices</h2><p>This one is connected. A phone is optional.</p>{NATIVE ? <p className="muted">You are on your phone already.</p> : <Pairing />}</>}
          {step === 5 && <><h2>Privacy</h2><p>Memory, settings and keys saved in the app stay on the computer that runs Slipstream. A connected model, speech or search provider receives only what a request needs. Your location is never detected.</p></>}
          {step === 6 && <Ready />}
        </div>
        <footer>
          <button type="button" className="chip" onClick={() => setStep(step - 1)} disabled={step === 0}>Back</button>
          {step < STEPS.length - 1 && <button type="button" className="link" onClick={close}>Skip setup</button>}
          <button type="button" className="chip primary" onClick={next}>{step === STEPS.length - 1 ? "Start using Slipstream" : step === 0 ? "Get started" : "Continue"}</button>
        </footer>
      </section>
    </div>
  );
}
