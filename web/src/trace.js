// Stage-by-stage trace of the web screen (mic, speech, transcription, wake decision, request, speech out).
// Kept in window.__trace, printed to the console, and sent in batches to the backend (GET /api/v1/client-log shows it).
import { BASE, headers } from "./api.js";

const ID = Math.random().toString(36).slice(2, 6);
const queue = [];
let timer = null;

export function trace(stage, detail = {}) {
  const e = { t: new Date().toISOString().slice(11, 23), surface: "web", id: ID, stage, ...detail };
  (window.__trace ||= []).push(e);
  if (window.__trace.length > 400) window.__trace.shift();
  console.debug("[web]", stage, detail);
  queue.push(e);
  if (!timer) timer = setTimeout(async () => {
    timer = null;
    const batch = queue.splice(0, 50);
    try {
      await fetch(BASE + "/api/v1/client-log", { method: "POST", keepalive: true, headers: headers({ "content-type": "application/json" }), body: JSON.stringify({ events: batch }) });
    } catch { /* logging must never break the page */ }
  }, 600);
}

addEventListener("error", (e) => trace("js.error", { message: e.message, at: `${(e.filename || "").split("/").pop()}:${e.lineno}` }));
addEventListener("unhandledrejection", (e) => trace("js.rejection", { message: String(e.reason?.message || e.reason).slice(0, 120) }));
