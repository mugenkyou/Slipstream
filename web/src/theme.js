import { useEffect, useState } from "react";
import { api } from "./api.js";

// Appearance and picture settings live on the server (the desktop WebView forgets localStorage); the local copy only
// paints the first frame in the right colours (see index.html).
const KEY = "slipstream.ui";
const DEFAULTS = { theme: "system", density: "comfortable", motion: "auto", onboarded: false, avatar_seed: "", avatar_image: "", approve_messages: true, nickname: "Pilot", greeting: "Hey", wake_slipstream: true, wake_heard: "", stt_engine: "whisper", stt_fallback: true, wake_enabled: true,
  gender: "", language: "auto", reply_style: "balanced", tts_voice: "", tts_speed: 1, mic_label: "", screen_reading: "" };
const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } };
const dark = matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set();
let prefs = { ...DEFAULTS, ...read() };
let loaded = false;

export const resolved = (theme) => (theme === "system" ? (dark.matches ? "dark" : "light") : theme);
function apply() {
  const d = document.documentElement.dataset;
  d.theme = resolved(prefs.theme);
  d.density = prefs.density;
  d.motion = prefs.motion;
  try { localStorage.setItem(KEY, JSON.stringify({ theme: prefs.theme, density: prefs.density, motion: prefs.motion })); } catch { /* private mode */ }
  listeners.forEach((f) => f());
}
dark.addEventListener("change", apply);
apply();

export const currentPrefs = () => prefs;
// One request however many parts of the page ask, and a save waits for it: a late answer would show the old value again.
let loading = null;
const loadPrefs = () => (loading ||= api("/api/v1/ui").then((p) => { prefs = p; loaded = true; apply(); })
  .catch(() => { /* offline: keep what we have */ }).finally(() => { loading = null; }));
export async function savePrefs(values) {
  if (!loaded) await loadPrefs();
  const before = prefs;
  prefs = { ...prefs, ...values };
  apply();
  // only this save's own settings are taken from the answer: another save may be under way, and its change must not flip back
  const only = (from) => { prefs = { ...prefs, ...Object.fromEntries(Object.keys(values).map((k) => [k, from[k]])) }; apply(); };
  try { only(await api("/api/v1/ui", { method: "PUT", body: JSON.stringify(values) })); }
  catch (e) { only(before); throw e; }
}
export function usePrefs() {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    listeners.add(f);
    if (!loaded) loadPrefs(); else f();
    return () => listeners.delete(f);
  }, []);
  return [prefs, savePrefs, loaded];
}
