// The one place the web app opens a microphone. It uses the one chosen in Settings > Voice and audio (kept on this PC's
// Slipstream by name, because the browser's own ids change), and says whether a microphone is open right now.
import { useEffect, useState } from "react";
import { NATIVE } from "./api.js";
import { currentPrefs } from "./theme.js";

const open = new Set();
const listeners = new Set();
const tell = () => listeners.forEach((f) => f(open.size > 0));

function track(stream) {
  open.add(stream); tell();
  const track0 = stream.getAudioTracks()[0], stop = track0.stop.bind(track0);
  const gone = () => { if (open.delete(stream)) tell(); free(); };
  track0.stop = () => { stop(); gone(); };
  track0.addEventListener("ended", gone);
  return stream;
}

export const inputs = async () => (await navigator.mediaDevices.enumerateDevices())
  .filter((d) => d.kind === "audioinput" && d.label && !["default", "communications"].includes(d.deviceId));

// The bar listens for the wake phrase in the background: it gives the microphone up while this page uses it, and gets it back
// afterwards (or when this page closes), so nothing is ever recorded twice. See holdMic() in overlay.html.
let release = null;
const free = () => { if (!open.size) { release?.(); release = null; } };
const hold = () => new Promise((ready) => {
  if (!navigator.locks || NATIVE) return ready();
  navigator.locks.request("slipstream-mic", { steal: true }, () => new Promise((done) => { release = done; ready(); })).catch(() => {});
});

export async function openMic(...args) {
  await hold();
  try { return await grab(...args); } catch (e) { free(); throw e; }
}

async function grab(audio = {}, wanted = currentPrefs().mic_label) {
  const any = () => navigator.mediaDevices.getUserMedia({ audio });
  if (!wanted || NATIVE) return track(await any());
  let first = null;
  if (!(await inputs()).length) first = await any();          // names are hidden until a microphone was allowed once
  const device = (await inputs()).find((d) => d.label === wanted);
  if (!device) return track(first || await any());            // unplugged: the default one, not silence
  first?.getTracks().forEach((t) => t.stop());
  try { return track(await navigator.mediaDevices.getUserMedia({ audio: { ...audio, deviceId: { exact: device.deviceId } } })); }
  catch (e) { if (e.name === "NotAllowedError") throw e; return track(await any()); }
}

// Why the microphone did not open, in words that say what to do.
export const micProblem = (e) => (!navigator.mediaDevices
  ? "This browser only allows the microphone on a secure page. Use the Slipstream app on this device, or Slipstream on the computer."
  : { NotAllowedError: "The microphone is blocked. Allow it for Slipstream in Windows Settings > Privacy > Microphone, or in the browser.",
    NotFoundError: "No microphone was found. Connect one and try again.",
    NotReadableError: "Another app is using the microphone. Close it and try again." }[e.name] || `The microphone did not open: ${e.message}`);

export function useMicOpen() {
  const [on, setOn] = useState(open.size > 0);
  useEffect(() => { listeners.add(setOn); return () => listeners.delete(setOn); }, []);
  return on;
}
