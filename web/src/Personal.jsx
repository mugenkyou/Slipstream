import { useEffect, useState } from "react";
import { NATIVE, api } from "./api.js";
import { savePrefs, usePrefs } from "./theme.js";
import { Status, useApi } from "./ui.jsx";

export const LANGUAGES = [["auto", "Follow my message"], ["en", "English only"], ["hi", "Hindi"], ["te", "Telugu"]];
const GENDERS = [["", "Not set"], ["female", "Female"], ["male", "Male"], ["nonbinary", "Non-binary"], ["undisclosed", "Prefer not to say"]];
export const STYLES = [["short", "Short"], ["balanced", "Balanced"], ["detailed", "Detailed"]];

// A setting saved the moment it is picked, with the reason when it could not be.
export function Pick({ id, name, options, hint, disabled }) {
  const [prefs, , loaded] = usePrefs();
  const [error, setError] = useState("");
  return (
    <div className="setting">
      <label htmlFor={`pick-${id}`}>{name}{hint && <small className="muted">{hint}</small>}</label>
      <select id={`pick-${id}`} value={prefs[id] ?? ""} disabled={!loaded || disabled}
        onChange={(e) => savePrefs({ [id]: e.target.value }).then(() => setError(""), (x) => setError(x.message))}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
      {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
    </div>
  );
}

export const LanguagePick = () => <Pick id="language" name="Preferred language" options={LANGUAGES} hint="English only: what you say is always taken as English and never translated, and answers are in English. Otherwise Slipstream answers in the language you use, and your choice is for when a message does not show one." />;
export const GenderPick = () => <Pick id="gender" name="Gender (optional)" options={GENDERS} hint="Only kept in your profile. Slipstream never uses it to guess anything about you." />;

const APPROVAL = [[true, "Keep approval on (recommended)", "Slipstream shows you each email and chat message and waits for your Yes. No answer means it is not sent."],
  [false, "Turn approval off", "Emails and chat messages go out straight away, without showing you first. If Slipstream misheard you, the wrong message is sent and can’t be taken back."]];

// The one question about messages, the same in setup and in Settings. What the switch cannot change is enforced in backend/app/risk.py.
export function ApprovalPick({ value, onPick, disabled }) {
  return (
    <fieldset className="approval" disabled={disabled}>
      <legend>Before Slipstream sends a message for you</legend>
      {APPROVAL.map(([v, name, why]) => (
        <label className={`switch ${value === v ? "on" : ""}`} key={name}><input type="radio" name="approve_messages" checked={value === v} onChange={() => onPick(v)} /><span>{name}<small>{why}</small></span></label>))}
      <p className="muted">Either way, Slipstream still asks before payments, deletions, posting or submitting something online, and anything it isn’t sure about. It never types or sends passwords, codes or card numbers.</p>
    </fieldset>
  );
}

const TONE = { allowed: ["on", "Allowed"], blocked: ["bad", "Blocked in Windows"], unknown: ["", "Can’t be read here"], on: ["on", "Enabled"], off: ["", "Disabled"],
  starting: ["", "Starting"], waiting: ["", "Waiting for a phone"] };

// What Windows and Slipstream really allow, read again every few seconds so a change made in Windows shows up here.
// Pictures of the screen leave this computer only while this is on. Shown on the computer itself.
export function ScreenReading() {
  const { data } = useApi("/api/v1/desktop/permissions");
  const [prefs, save, loaded] = usePrefs();
  const [error, setError] = useState("");
  const now = data?.permissions.find((p) => p.id === "screen");
  if (!now) return null;
  return (<>
    <label className="switch"><input type="checkbox" checked={prefs.screen_reading ? prefs.screen_reading === "on" : now.state === "on"} disabled={!loaded}
      onChange={(e) => save({ screen_reading: e.target.checked ? "on" : "off" }).then(() => setError(""), (x) => setError(x.message))} />
      <span>Allow screen reading<small>When a request needs it, Slipstream sends a picture of your screen to the AI service you connected, with everything visible on it. A blue light shows while it looks. It needs an AI service whose model reads pictures, such as Google Gemini.</small></span></label>
    {error && <p className="err" role="alert">Couldn’t save: {error}</p>}
  </>);
}

export function Permissions({ extra = {} }) {
  const { data, error } = useApi("/api/v1/desktop/permissions", { every: 3000 });
  const [problem, setProblem] = useState("");
  if (!data) return <p className="muted">{error ? "These are shown on the computer that runs Slipstream." : "Checking…"}</p>;
  return (
    <div className="permlist">
      <ScreenReading />
      {data.permissions.filter((p) => p.id !== "screen").map((p) => (
        <div className="perm" key={p.id}>
          <div><strong>{p.name}</strong><small>{p.why}</small>{extra[p.id]}</div>
          <div className="engpills"><Status tone={TONE[p.state][0]}>{TONE[p.state][1]}</Status>
            {p.can_open && p.state !== "allowed" && <button type="button" className="chip" onClick={() => api(`/api/v1/desktop/permissions/${p.id}/open`, { method: "POST" }).then(() => setProblem(""), (e) => setProblem(e.message))}>Open Windows settings</button>}</div>
        </div>))}
      {problem && <p className="err" role="alert">{problem}</p>}
    </div>
  );
}

const readPhone = () => { try { return JSON.parse(NATIVE.permissions()); } catch { return null; } };
const PHONE = [["microphone", "Microphone", "To hear you when you press the microphone button."],
  ["notifications", "Notifications", "To tell you about reminders and when Slipstream needs you."]];
export const phoneAllows = () => (NATIVE && typeof NATIVE.permissions === "function" ? readPhone() : null);

// The phone's real permission states, from Android itself. Older versions of the app cannot tell, and then nothing is claimed.
export function PhonePermissions({ basic = false }) {
  const [now, setNow] = useState(phoneAllows);
  const [reach, setReach] = useState(() => { try { return JSON.parse(NATIVE.status()); } catch { return {}; } });
  useEffect(() => {
    const t = setInterval(() => { setNow(phoneAllows()); try { setReach(JSON.parse(NATIVE.status())); } catch { /* older app */ } }, 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="permlist">
      {now ? PHONE.map(([id, name, why]) => (
        <div className="perm" key={id}>
          <div><strong>{name}</strong><small>{why}{now[id] === "blocked" && " Android won’t ask again, so allow it in the app’s settings: Permissions."}</small></div>
          <div className="engpills"><Status tone={now[id] === "granted" ? "on" : now[id] === "blocked" ? "bad" : ""}>{now[id] === "granted" ? "Allowed" : now[id] === "blocked" ? "Blocked" : "Not allowed yet"}</Status>
            {now[id] === "ask" && <button type="button" className="chip primary" onClick={() => NATIVE.askPermission(id)}>Allow</button>}
            {now[id] === "blocked" && <button type="button" className="chip primary" onClick={() => NATIVE.openAppSettings()}>Open settings</button>}</div>
        </div>)) : <p className="muted">This version of the app asked Android for the microphone and notifications by itself. Update the app to see and change them here.</p>}
      {!basic && [["hands", "Phone hands", "Lets Slipstream open apps, tap and type for you. You switch it on in Android’s Accessibility settings.", () => NATIVE.openAccessibility()],
        ["notifications", "Reading notifications", "Lets Slipstream read your notifications when you ask about them.", () => NATIVE.openNotificationAccess()]].map(([id, name, why, open]) => (
        <div className="perm" key={name}><div><strong>{name}</strong><small>{why}</small></div>
          <div className="engpills"><Status tone={reach[id] ? "on" : ""}>{reach[id] ? "Enabled" : "Disabled"}</Status><button type="button" className="chip" onClick={open}>{reach[id] ? "Change" : "Turn on"}</button></div></div>))}
    </div>
  );
}
