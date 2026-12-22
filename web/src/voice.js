// Push-to-talk + spoken replies, with an audio level for the Thread. Uses the backend's /voice/* (OpenAI or Sarvam).
import { BASE, NATIVE, headers } from "./api.js";
import { trace } from "./trace.js";

let ac;
const ctx = () => (ac ||= new (window.AudioContext || window.webkitAudioContext)());

// Inside the Android app the microphone, transcription and levels come from the native bridge.
function nativeRecording(onLevel) {
  let finish;
  window.__native = {
    ...(window.__native || {}),
    level: (l) => onLevel(Math.min(1, Number(l) || 0)),
    transcribing: () => {},
    transcript: (p) => finish?.(typeof p === "string" ? JSON.parse(p) : p),
    callState: () => {},
    refresh: () => {},
  };
  NATIVE.startListening();
  return Promise.resolve(() => new Promise((resolve) => { finish = resolve; NATIVE.stopListening(); }));
}

export async function startRecording(onLevel) {
  await ctx().resume();
  if (NATIVE) return nativeRecording(onLevel);
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  const rec = new MediaRecorder(stream);
  const chunks = [];
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const an = ctx().createAnalyser();
  an.fftSize = 1024;
  ctx().createMediaStreamSource(stream).connect(an);
  const buf = new Uint8Array(an.fftSize);
  let alive = true;
  (function loop() {
    if (!alive) return onLevel(0);
    an.getByteTimeDomainData(buf);
    let s = 0;
    for (const v of buf) s += (v - 128) ** 2;
    onLevel(Math.min(1, Math.sqrt(s / buf.length) / 40));
    requestAnimationFrame(loop);
  })();
  rec.start();
  return () =>
    new Promise((resolve) => {
      rec.onstop = () => {
        alive = false;
        stream.getTracks().forEach((t) => t.stop());
        resolve(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
      };
      rec.stop();
    });
}

// ---- Hands-free conversation (browsers): the mic stays open, a sentence is sent when you stop talking, and
// talking over the answer stops it. Same tuning as the notification bar: in the middle, not too sensitive, not deaf.
const MIN_LEVEL = 0.012, NOISE_MULT = 3.5, ONSET_MS = 120, MIN_SPEECH_MS = 200, END_SILENCE_MS = 900, MAX_CLIP_MS = 30000;

let chaining = false;                         // true for the whole answer, also in the gap between its sentences
export const isSpeaking = () => !!playing || chaining;

function wav(frames, rate) {
  const n = frames.reduce((a, f) => a + f.length, 0);
  const view = new DataView(new ArrayBuffer(44 + n * 2));
  const tag = (o, s) => [...s].forEach((ch, i) => view.setUint8(o + i, ch.charCodeAt(0)));
  tag(0, "RIFF"); view.setUint32(4, 36 + n * 2, true); tag(8, "WAVE"); tag(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  tag(36, "data"); view.setUint32(40, n * 2, true);
  let o = 44;
  for (const f of frames) for (const v of f) { view.setInt16(o, Math.round(Math.max(-1, Math.min(1, v)) * 32767), true); o += 2; }
  return new Blob([view], { type: "audio/wav" });
}

const IDLE_OFF_MS = 90 * 1000;       // no speech for this long: the mic switches itself off

export async function startConversation({ onLevel = () => {}, onHeard = () => {}, onUtterance, onIdle = () => {} }) {
  const c = ctx();
  trace("mic.on", { state: c.state });
  await c.resume();
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  const src = c.createMediaStreamSource(stream);
  const proc = c.createScriptProcessor(1024, 1, 1);
  const quiet = c.createGain();
  quiet.gain.value = 0;                                       // keeps the graph running without playing the mic back
  src.connect(proc); proc.connect(quiet); quiet.connect(c.destination);
  trace("mic.ready", { sampleRate: c.sampleRate });
  const frameMs = (1024 / c.sampleRate) * 1000;
  let preroll = [], capture = null, onset = 0, noise = 0.003, talkOver = 0, echo = 0, wasSpeaking = false, speakStart = 0, alive = true;
  let lastActivity = Date.now();
  const idleTimer = setInterval(() => {                     // the mic never stays open on its own
    if (alive && !capture && !isSpeaking() && Date.now() - lastActivity > IDLE_OFF_MS) onIdle("quiet");
  }, 5000);
  const hide = () => { if (document.hidden && alive) onIdle("hidden"); };    // the app or tab went to the background
  document.addEventListener("visibilitychange", hide);
  proc.onaudioprocess = (e) => {
    if (!alive) return;
    const x = new Float32Array(e.inputBuffer.getChannelData(0));
    let sum = 0;
    for (const v of x) sum += v * v;
    const level = Math.sqrt(sum / x.length);
    onLevel(Math.min(1, level * 3.2));
    const speaking = isSpeaking();
    if (speaking && !wasSpeaking) { echo = 0; speakStart = performance.now(); }
    wasSpeaking = speaking;
    if (speaking && !capture) {                               // barge-in: learn its own leak, cut in when you are clearly louder
      preroll.push(x); if (preroll.length > 14) preroll.shift();
      const loud = performance.now() - speakStart > 120 && level >= Math.max(MIN_LEVEL + 0.003, echo * 1.35, noise * 2.8);
      talkOver = loud ? talkOver + frameMs : Math.max(0, talkOver - frameMs);
      if (!loud) echo = Math.max(level, echo * 0.97);
      if (talkOver >= 115) { talkOver = 0; stopSpeaking(); capture = { frames: [...preroll], speech: 180, silence: 0, at: performance.now() }; onHeard(); }
      return;
    }
    // words end softly: once someone is talking, quieter sound still counts, so the last word is not cut off
    const voiced = level >= (capture ? Math.max(MIN_LEVEL / 2, noise * 2) : Math.max(MIN_LEVEL, noise * NOISE_MULT));
    if (voiced) lastActivity = Date.now();
    if (!capture) {
      preroll.push(x); if (preroll.length > 10) preroll.shift();
      onset = voiced ? onset + frameMs : 0;
      if (onset >= ONSET_MS) { capture = { frames: [...preroll], speech: onset, silence: 0, at: performance.now() }; trace("speech.start", { level: +level.toFixed(4), noise: +noise.toFixed(4) }); onHeard(); }
      else if (!voiced) noise = noise * 0.95 + level * 0.05;
      return;
    }
    capture.frames.push(x);
    capture.speech += voiced ? frameMs : 0;
    capture.silence = voiced ? 0 : capture.silence + frameMs;
    if (capture.silence < END_SILENCE_MS && capture.frames.length * frameMs < MAX_CLIP_MS) return;
    const { frames, speech, silence, at } = capture;
    capture = null; preroll = []; onset = 0;
    trace(speech >= MIN_SPEECH_MS ? "speech.end" : "speech.dropped", { speech_ms: Math.round(speech), total_ms: Math.round(frames.length * frameMs), min_ms: MIN_SPEECH_MS });
    if (speech >= MIN_SPEECH_MS) {
      const trim = Math.max(0, Math.floor((silence - 300) / frameMs));
      onUtterance(wav(trim ? frames.slice(0, -trim) : frames, c.sampleRate), at);
    }
  };
  const stop = async (flush = true) => {
    trace("mic.off", { flush, capturing: !!capture });
    clearInterval(idleTimer);
    document.removeEventListener("visibilitychange", hide);
    if (flush && capture && capture.speech >= MIN_SPEECH_MS) onUtterance(wav(capture.frames, c.sampleRate), capture.at);   // spoke then muted: still send it
    capture = null;
    alive = false;
    proc.onaudioprocess = null;
    try { proc.disconnect(); src.disconnect(); } catch { /* already disconnected */ }
    stream.getTracks().forEach((t) => t.stop());
    onLevel(0);
  };
  stop.conversation = true;
  stop.hearing = () => !!capture;                             // someone is in the middle of a sentence
  return stop;
}

// listening: "idle" (an open mic: needs the wake phrase), "open" (may talk without it) or "" (press to talk)
export async function transcribe(blob, listening = "") {
  const fd = new FormData();
  fd.append("audio", blob, blob.type.includes("wav") ? "speech.wav" : blob.type.includes("mp4") ? "speech.mp4" : "speech.webm");
  if (listening) fd.append("listening", listening);
  const r = await fetch(BASE + "/api/v1/voice/transcribe", {
    method: "POST", body: fd, headers: headers(), signal: AbortSignal.timeout(listening === "idle" ? 40000 : 20000),
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}

let playing = null, generation = 0;
export function stopSpeaking() {                 // a new request or the mic cuts the answer off
  generation++;
  try { playing?.stop(); } catch { /* already finished */ }
  playing = null;
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}

// The first sentence is voiced and played while the rest is still being made, so the answer starts after ~1 s, not after
// the whole text has been synthesized (long answers used to wait 2-4 s in silence).
function chunks(text) {
  const t = (text || "").trim();
  if (t.length <= 130) return [t];
  const m = t.match(/^[\s\S]{40,200}?[.!?।](?=\s|$)/);          // the first sentence (at least 40 chars so "Hi." isn't alone)
  if (!m) return [t];
  const rest = t.slice(m[0].length).trim();
  return rest ? [m[0].trim(), rest] : [t];
}

async function clip(text, lang) {
  const r = await fetch(BASE + "/api/v1/voice/speak", {
    method: "POST",
    headers: headers({ "content-type": "application/json" }),
    body: JSON.stringify({ text, language: lang }),
    signal: AbortSignal.timeout(20000),
  });
  if (!r.ok) throw new Error("no tts");
  return ctx().decodeAudioData(await r.arrayBuffer());
}

function play(audio, onLevel) {
  return new Promise((resolve) => {
    const src = ctx().createBufferSource();
    playing = src;
    const an = ctx().createAnalyser();
    an.fftSize = 1024;
    src.buffer = audio;
    src.connect(an);
    an.connect(ctx().destination);
    const buf = new Uint8Array(an.fftSize);
    let on = true;
    src.onended = () => { on = false; if (playing === src) playing = null; onLevel(0); resolve(); };
    (function loop() {
      if (!on) return;
      an.getByteTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += (v - 128) ** 2;
      onLevel(Math.min(1, Math.sqrt(sum / buf.length) / 40));
      requestAnimationFrame(loop);
    })();
    src.start();
  });
}

export async function speak(text, onLevel, onEnd, lang = "en-IN") {
  const mine = ++generation;
  chaining = true;
  try {
    const parts = chunks(text);
    const pending = parts.map((t) => clip(t, lang));            // all sentences are requested at once
    pending.slice(1).forEach((q) => q.catch(() => {}));          // a late failure is handled when its turn comes
    await ctx().resume().catch(() => {});                       // a WebView starts the audio context suspended: wake it
    if (ctx().state !== "running") throw new Error("audio blocked");   // -> falls back to the device voice
    for (const q of pending) {
      const audio = await q;
      if (mine !== generation) break;                           // stopped (new request / the user talked over it)
      await play(audio, onLevel);
      if (mine !== generation) break;
    }
    chaining = false;
    onEnd();
  } catch {
    chaining = false;
    onEnd(false);
  }
}
