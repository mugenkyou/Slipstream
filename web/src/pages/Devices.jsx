import { useEffect, useRef, useState } from "react";
import { DesktopCard, useDesktop } from "../Desktop.jsx";
import { NATIVE, api, signed } from "../api.js";
import { PhonePermissions } from "../Personal.jsx";
import { Card, Choice, Page, Status, ago, useApi } from "../ui.jsx";

const QR_LIFE_MS = 240000;                       // a code works for five minutes: draw a new one before that

export function Bar() {
  const [s, setS] = useState(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    api("/api/v1/slipstream").then(setS).catch((e) => setNote(e.message));
  }, []);
  const save = async (change) => {
    setNote("");
    try { const r = await api("/api/v1/slipstream", { method: "PUT", body: JSON.stringify(change) }); setS((p) => ({ ...p, ...r })); }
    catch (e) { setNote(e.message); }
  };
  return (
    <Card title="Slipstream bar" aside={<small className="muted">This PC · applies right away</small>}>
      {!s?.available ? <p className="muted">{s ? "The bar is only available on the Windows computer that runs Slipstream, with the desktop app installed." : "Checking…"}</p> : <>
        <div className="health"><i className={s.running ? "up" : ""} /><span>Slipstream bar</span><small>{s.running ? "running" : "not running"}</small></div>
        <Choice name="Desktop look" value={s.style || "bar"} onPick={(style) => save({ style })} options={[["bar", "Bar"], ["round", "Round"]]} />
        {[["keep_island", "Keep Slipstream Island running", "Keep the Slipstream Island available when the main Slipstream window is closed."],
          ["cursor_everywhere", "Slipstream pointer while Slipstream is working", "At rest you keep your own Windows pointer."],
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

// The QR holds a code that works once and for five minutes, never the access token. Says when a phone really arrived.
export function Pairing() {
  const [round, setRound] = useState(0);
  const { data } = useApi("/api/v1/clients", { every: 3000 });
  const before = useRef(null);
  useEffect(() => { const t = setInterval(() => setRound((n) => n + 1), QR_LIFE_MS); return () => clearInterval(t); }, []);
  useEffect(() => { if (data && !before.current) before.current = new Map(data.clients.map((c) => [c.id, c.access])); }, [data]);
  const joined = before.current && data?.clients.find((c) => c.access === "own" && before.current.get(c.id) !== "own");
  return (
    <>
      <div className="pairing">
        <img key={round} src={signed(`/api/v1/pair/qr.svg?n=${round}`)} width="150" height="150" alt="QR code to connect a phone" />
        <div>
          <p>Scan with your phone’s camera (same Wi-Fi, VPN off), then tap “Connect this device” and “Open Slipstream”.</p>
          <p className="muted">The code works once and changes every few minutes. A connected phone shares your chats and memory, can ask Slipstream to act, and can answer questions that wait for your Yes.</p>
          <button type="button" className="chip" onClick={() => setRound((n) => n + 1)}>New code</button>
        </div>
      </div>
      <p role="status" className={joined ? "okline" : "muted"}>{joined ? `✓ Connected: ${joined.label}` : "Waiting for a phone…"}</p>
      <details className="more"><summary>It doesn’t connect</summary>
        <ul className="plain">
          <li>The phone and this computer must be on the same Wi-Fi, and VPN off on both. Guest networks often keep devices apart.</li>
          <li>If Windows asked about network access for Slipstream or Python, it must be allowed on private networks.</li>
          <li>“This code was used or is too old”: press New code and scan again.</li>
          <li>It worked before and stopped: the computer’s address may have changed. Scan a new code.</li>
        </ul></details>
    </>
  );
}

export function Phone() {
  const [desktop] = useDesktop();
  const { data } = useApi("/api/v1/devices", { every: 5000 });
  const hands = useApi("/api/v1/phone/status", { every: 5000 });
  const phone = data?.devices?.phone, info = hands.data?.info || {}, on = Boolean(hands.data?.online);
  return (
    <Card title="Phone" aside={data && <Status tone={phone?.online ? "on" : ""}>{phone?.online ? "Connected" : phone ? "Disconnected" : "Never connected"}</Status>}>
      {phone && <>
        <p><strong>{info.model || phone.name}</strong>{info.android && ` · Android ${info.android}`} · last connection {ago(phone.last_seen)}</p>
        <div className="health"><i className={on ? "up" : ""} /><span>Phone hands (open apps, tap and type for you)</span><small>{on ? (info.screen_on === false ? "on, screen is off" : "on") : "off or out of reach"}</small></div>
        {!on && phone.online && <p className="muted">The phone is connected but Slipstream cannot act on it. On the phone, open Settings &gt; Desktop and devices &gt; This phone.</p>}
      </>}
      {desktop?.shell && !desktop.lan
        ? <p className="notice">Phones can’t reach this computer yet. Turn on “Let my Android phone connect” under Desktop app, then the code to scan appears here.</p>
        : <details className="more" open={Boolean(data) && !phone}><summary>{phone ? "Connect another phone, or this one again" : "Connect a phone"}</summary><Pairing /></details>}
    </Card>
  );
}

const ACCESS = { main: "uses the main access code", own: "paired", ended: "disconnected" };

// Every browser or app that has signed in, so a stranger who scanned a code is visible and can be cut off.
export function Access() {
  const { data, error, reload } = useApi("/api/v1/clients", { every: 15000 });
  const [problem, setProblem] = useState("");
  const [sure, setSure] = useState("");
  const rows = data?.clients || [];
  const disconnect = async (id) => {
    setProblem(""); setSure("");
    try { await api(`/api/v1/clients/${id}/disconnect`, { method: "POST" }); } catch (e) { setProblem(e.message); }
    reload();
  };
  return (
    <Card title="Devices with access" aside={<small className="muted">{rows.filter((r) => r.access !== "ended").length} with access</small>}>
      <p className="muted provnote">Every browser and phone that has signed in to this Slipstream. A paired phone can be disconnected on its own; to connect it again, scan a new code.</p>
      {!data && <p className={error ? "err" : "muted"} role={error ? "alert" : undefined}>{error ? `Couldn’t load the list: ${error}` : "Loading…"}</p>}
      {data && rows.length === 0 && <p className="muted">Nothing yet.</p>}
      {rows.map((r) => (
        <div className="devrow" key={r.id}>
          <div>{r.label}{r.you ? " (this device)" : ""}<small>{r.ip} · {ACCESS[r.access]} · first seen {ago(r.first_seen)} · {r.requests} visits</small></div>
          {r.active ? <span className="live">active now</span> : <small>{ago(r.last_seen)}</small>}
          {data.owner && r.access === "own" && (sure === r.id
            ? <><button type="button" className="chip" onClick={() => disconnect(r.id)}>Yes, disconnect</button><button type="button" className="chip" onClick={() => setSure("")}>Keep</button></>
            : <button type="button" className="chip" onClick={() => setSure(r.id)} aria-label={`Disconnect ${r.label}`}>Disconnect</button>)}
        </div>
      ))}
      {problem && <p className="err" role="alert">{problem}</p>}
      <details className="more"><summary>Sign out everything at once</summary><p className="muted">Devices that use the main access code can only be signed out together, by changing it. On your own PC: quit Slipstream, delete the file named <code>token</code> in its data folder, then start it again. Hosted copy: run <code>deploy/publish.py --rotate-token</code>. A code you set yourself as <code>APP_TOKEN</code> is changed there.</p></details>
    </Card>
  );
}

export function ThisPhone() {
  return (
    <Card title="This phone" aside={<small className="muted">Phone only</small>}>
      <PhonePermissions />
      <p className="muted">“Sync now” copies contacts, messages, call log and calendar into your memory. Android asks you first, and it stays off until you use it.</p>
      <div className="actions">
        <SyncNow />
        <button className="chip" onClick={() => NATIVE.openSettings()}>Server</button>
      </div>
      <FloatingBubble />
    </Card>
  );
}

export default function Devices() {
  return (
    <Page title="Devices" sub="This computer, your phone, and everything that has access.">
      {NATIVE ? <ThisPhone /> : <><DesktopCard /><Bar /><Phone /></>}
      <Access />
    </Page>
  );
}
