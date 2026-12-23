// Token from ?token= or localStorage; this page identifies which device/surface it is (laptop browser or the phone app).
const qs = new URLSearchParams(location.search);
export const store = (k, v) => { try { if (v === undefined) return localStorage.getItem("slipstream." + k); localStorage.setItem("slipstream." + k, v); } catch { return null; } };
export const TOKEN = qs.get("token") || store("token") || "";
if (qs.get("token")) store("token", qs.get("token"));
export const NATIVE = typeof window !== "undefined" ? window.SlipstreamNative || null : null;   // the Android app's bridge
export const DEVICE = NATIVE ? "phone" : "desktop";
export const SURFACE = NATIVE ? "phone" : "web";
export const BASE = "";   // always this server: an address taken from the link would be handed the token
// For links and images, which cannot send a header.
export const signed = (url) => (TOKEN && url.startsWith("/") ? `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(TOKEN)}` : url);
export const NEW_CLIENT = !store("client");            // read before the id is made: this device has never opened Slipstream
const clientId = () => { let id = store("client"); if (!id) { id = Math.random().toString(36).slice(2, 12) + Date.now().toString(36); store("client", id); } return id; };
export const CLIENT = clientId();
export const headers = (extra = {}) => ({ "X-Equal-Surface": SURFACE, "X-Equal-Device": DEVICE, "X-Equal-Mic": "3", "X-Equal-Client": CLIENT, ...(TOKEN ? { "X-Equal-Token": TOKEN } : {}), ...extra });

export async function api(path, opt = {}) {
  const r = await fetch(BASE + path, { ...opt, headers: headers({ "content-type": "application/json", ...(opt.headers || {}) }) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}
