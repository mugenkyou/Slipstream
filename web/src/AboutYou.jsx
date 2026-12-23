import { useCallback, useEffect, useState } from "react";
import { NATIVE, api } from "./api.js";
import { savePrefs, usePrefs } from "./theme.js";

export const FIELDS = [
  { key: "name", label: "Your name", placeholder: "Sachin Patel" },
  { key: "call_me", label: "What should I call you?", placeholder: "Sachin" },
  { key: "pronouns", label: "Your pronouns (optional)", placeholder: "she/her, he/him, they/them", extra: true },
  { key: "city", label: "Your city (optional)", placeholder: "Hyderabad", hint: "Only used when you ask for places nearby. Never detected, only what you type." },
  { key: "work", label: "What you do (optional)", placeholder: "Building AI agents" },
  { key: "about", label: "Anything else I should know (optional)", placeholder: "I like short answers.", long: true },
];

// One shared copy of the profile for the sidebar row and the profile page, refreshed whenever any of them saves.
export function useProfile() {
  const [profile, setProfile] = useState(null);
  const load = useCallback(() => api("/api/v1/profile").then(setProfile).catch(() => {}), []);
  useEffect(() => {
    load();
    window.addEventListener("slipstream:profile", load);
    return () => window.removeEventListener("slipstream:profile", load);
  }, [load]);
  return [profile, load];
}

async function saveProfile(values) {
  await api("/api/v1/profile", { method: "PUT", body: JSON.stringify(values) });
  window.dispatchEvent(new Event("slipstream:profile"));
}

export function Form({ initial, fields, submitLabel, onSaved }) {
  const [form, setForm] = useState(initial || {});
  const [state, setState] = useState("");
  useEffect(() => { setForm(initial || {}); }, [initial]);
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setState(""); };
  const submit = async (e) => {
    e.preventDefault();
    setState("Saving…");
    try {
      await saveProfile(Object.fromEntries(fields.map((f) => [f.key, form[f.key] || ""])));
      setState("Saved. Slipstream knows this now.");
      onSaved?.();
    } catch (err) { setState("Couldn’t save: " + err.message); }
  };
  return (
    <form onSubmit={submit} className="aboutform">
      {fields.map((f) => (
        <label key={f.key}>
          <span>{f.label}</span>
          {f.long
            ? <textarea rows={2} value={form[f.key] || ""} onChange={set(f.key)} placeholder={f.placeholder} maxLength={300} />
            : <input value={form[f.key] || ""} onChange={set(f.key)} placeholder={f.placeholder} maxLength={120} autoComplete="off" />}
          {f.hint && <small className="muted">{f.hint}</small>}
        </label>
      ))}
      <div className="memrow">
        <button className="chip primary" type="submit">{submitLabel}</button>
        {state && <small className="muted" role="status">{state}</small>}
      </div>
    </form>
  );
}

export const newSeed = () => Math.random().toString(36).slice(2, 12);

// The user's own picture (never the mascot): an upload, else a hand-drawn face (Humation, MIT) made offline from a saved
// random seed, else their initial.
export function Avatar({ big }) {
  const [profile] = useProfile();
  const [prefs, , loaded] = usePrefs();
  const name = (profile?.call_me || profile?.name || "").trim();
  const seed = prefs.avatar_seed;
  const [face, setFace] = useState("");
  const [broken, setBroken] = useState("");
  useEffect(() => { if (loaded && name && !seed) savePrefs({ avatar_seed: newSeed() }).catch(() => {}); }, [loaded, name, seed]);
  useEffect(() => {
    let stale = false;
    setFace("");
    if (seed) Promise.all([import("@humation/core"), import("@humation/assets-humation-1")])
      .then(([{ createAvatar }, { humation1 }]) => {
        if (!stale) setFace("data:image/svg+xml," + encodeURIComponent(createAvatar(humation1, { seed }).toString()));
      })
      .catch(() => {}); // the initial stays
    return () => { stale = true; };
  }, [seed]);
  const src = [prefs.avatar_image, face].find((s) => s && s !== broken);
  const size = big ? " big" : "";
  return src ? <img className={"avatar face" + size} src={src} onError={() => setBroken(src)} alt="" />
    : <span className={"avatar" + size} aria-hidden="true">{name ? name[0].toUpperCase() : "·"}</span>;
}

// A centre-cropped 256 px JPEG: small enough to store, and nothing but pixels survives (no EXIF).
async function shrink(file) {
  const img = await createImageBitmap(file);
  const side = Math.min(img.width, img.height);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  canvas.getContext("2d").drawImage(img, (img.width - side) / 2, (img.height - side) / 2, side, side, 0, 0, 256, 256);
  return canvas.toDataURL("image/jpeg", 0.86);
}

export function AvatarPicker() {
  const [prefs] = usePrefs();
  const [error, setError] = useState("");
  const save = async (values) => {
    setError("");
    try { await savePrefs(values); } catch (e) { setError(e.message); }
  };
  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    let picture;
    try { picture = await shrink(file); } catch { setError("That file isn't an image I can read."); return; }
    await save({ avatar_image: picture });
  };
  return (
    <>
      <div className="memrow">
        {/* the Android WebView has no file chooser yet, so no dead button there */}
        {!NATIVE && <label className="chip filebtn">Upload a picture<input type="file" accept="image/png,image/jpeg,image/webp" onChange={upload} /></label>}
        <button type="button" className="chip" onClick={() => save({ avatar_seed: newSeed(), avatar_image: "" })}>New generated face</button>
        {prefs.avatar_image && <button type="button" className="chip" onClick={() => save({ avatar_image: "" })}>Remove upload</button>}
      </div>
      {error && <p className="err" role="alert">{error}</p>}
    </>
  );
}

// The profile lives at the bottom of the left side: the picture with your name. It opens the Profile page.
export function ProfileRow({ onOpen, on }) {
  const [profile] = useProfile();
  const name = (profile?.call_me || profile?.name || "").trim();
  return (
    <button type="button" className={"profilerow" + (on ? " on" : "")} onClick={onOpen || (() => window.dispatchEvent(new Event("slipstream:open-profile")))} aria-label="Your profile">
      <Avatar />
      <span className="profilename">{name || "Set up your profile"}<small>{name ? "Your profile" : "So Slipstream knows you"}</small></span>
    </button>
  );
}
