import { useState } from "react";
import { Avatar, FIELDS, Form, newSeed, useProfile } from "../AboutYou.jsx";
import { savePrefs, usePrefs } from "../theme.js";
import { NATIVE } from "../api.js";
import { Card, Page } from "../ui.jsx";

// A centre-cropped 256 px JPEG: small enough to store, and nothing but pixels survives (no EXIF).
async function shrink(file) {
  const img = await createImageBitmap(file);
  const side = Math.min(img.width, img.height);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  canvas.getContext("2d").drawImage(img, (img.width - side) / 2, (img.height - side) / 2, side, side, 0, 0, 256, 256);
  return canvas.toDataURL("image/jpeg", 0.86);
}

export default function Profile() {
  const [profile] = useProfile();
  const [prefs] = usePrefs();
  const [error, setError] = useState("");
  const done = FIELDS.filter((f) => (profile?.[f.key] || "").trim()).length;
  const percent = Math.round((done / FIELDS.length) * 100);
  const save = async (values) => {
    setError("");
    try { await savePrefs(values); } catch (e) { setError(e.message); }
  };
  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try { await save({ avatar_image: await shrink(file) }); } catch { setError("That file isn't an image I can read."); }
  };

  return (
    <Page title="Profile" sub="Slipstream reads this on every request and keeps it in memory, so it knows who you are.">
      <section className="panel idcard">
        <Avatar big />
        <div>
          <h2>{profile?.call_me || profile?.name || "Hello there"}</h2>
          <p className="muted">{[profile?.work, profile?.city].filter(Boolean).join(" · ") || "Tell Slipstream a little about yourself."}</p>
          <div className="meter" role="meter" aria-valuenow={percent} aria-valuemin="0" aria-valuemax="100" aria-label="Profile completion"><i style={{ width: `${percent}%` }} /></div>
          <small>Profile {percent}% complete</small>
          <div className="memrow">
            {/* the Android WebView has no file chooser yet, so no dead button there */}
            {!NATIVE && <label className="chip filebtn">Upload a picture<input type="file" accept="image/png,image/jpeg,image/webp" onChange={upload} /></label>}
            <button type="button" className="chip" onClick={() => save({ avatar_seed: newSeed(), avatar_image: "" })}>New generated face</button>
            {prefs.avatar_image && <button type="button" className="chip" onClick={() => save({ avatar_image: "" })}>Remove upload</button>}
          </div>
          {error && <p className="err" role="alert">{error}</p>}
        </div>
      </section>
      <Card title="About you">
        <Form initial={profile} fields={FIELDS} submitLabel="Save profile" />
      </Card>
    </Page>
  );
}
