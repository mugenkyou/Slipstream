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
  const gone = () => { if (open.delete(stream)) tell(); };
  track0.stop = () => { stop(); gone(); };
  track0.addEventListener("ended", gone);
  return stream;
}

export const inputs = async () => (await navigator.mediaDevices.enumerateDevices())
  .filter((d) => d.kind === "audioinput" && d.label && !["default", "communications"].includes(d.deviceId));

export async function openMic(audio = {}, wanted = currentPrefs().mic_label) {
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

export function useMicOpen() {
  const [on, setOn] = useState(open.size > 0);
  useEffect(() => { listeners.add(setOn); return () => listeners.delete(setOn); }, []);
  return on;
}
