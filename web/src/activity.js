// One shared live feed of what Slipstream is doing (tool steps, team agents, pending approvals), polled from
// /api/v1/session/activity. The progress dropdown and the approval card both read it, so a question raised in the
// middle of a run (a Groww order, a message to approve) reaches the screen even while the request is still running.
import { useSyncExternalStore } from "react";
import { api } from "./api.js";

const EMPTY = { steps: [], agents: [], approvals: [], handoffs: [], active: false, now: 0 };
let feed = EMPTY;
let since = null;            // server time when the current request began (null = nothing to show yet, approvals only)
let busy = false;
let timer = null;
let subs = 0;
const listeners = new Set();
const emit = () => listeners.forEach((f) => f());

async function tick() {
  timer = null;
  try {
    const d = await api(`/api/v1/session/activity?after=${since ?? 1e12}`, { signal: AbortSignal.timeout(10000) });   // a hung poll must not silence cards
    feed = { ...d, steps: since == null ? [] : d.steps, agents: since == null ? [] : d.agents, handoffs: since == null ? [] : (d.handoffs || []) };
    emit();
  } catch { /* offline: try again */ }
  if (subs > 0) schedule();
}

function schedule() {
  if (timer) return;
  timer = setTimeout(tick, busy || feed.active ? 600 : 2500);
}

export async function activityBegin() {
  busy = true;
  try {
    const d = await api("/api/v1/session/activity?after=1e12");        // only to learn the server's clock
    since = d.now - 0.5;
  } catch {
    since = Date.now() / 1000 - 1;
  }
  feed = { ...feed, steps: [], agents: [], active: true };
  emit();
  clearTimeout(timer); timer = null;
  tick();
}

export function activityEnd() {
  busy = false;
  clearTimeout(timer); timer = null;
  tick();
}

export function useActivity() {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      subs += 1;
      schedule();
      return () => { listeners.delete(cb); subs -= 1; };
    },
    () => feed,
  );
}
