// The wake phrase: the name Slipstream is called by. What counts as the phrase is decided in one place, backend/app/wake.py, on the computer
// that runs Slipstream; this only asks what the phrase is and whether that computer can listen for it.
import { api } from "./api.js";

export const wake = { phrase: "Pilot", hands_free: false, window_s: 8 };

export async function openWake() {               // a microphone was opened: get the local recognizer ready
  try { Object.assign(wake, await api("/api/v1/voice/wake?warm=true")); }
  catch { wake.hands_free = false; }
  return wake;
}
