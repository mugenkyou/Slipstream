import { Avatar, AvatarPicker, FIELDS, Form, useProfile } from "../AboutYou.jsx";
import { GenderPick, LanguagePick } from "../Personal.jsx";
import { Card, Page } from "../ui.jsx";

export const PROFILE_ABOUT = "Slipstream reads this on every request and keeps it in memory, so it knows who you are.";

export function ProfileBody() {
  const [profile] = useProfile();
  const counted = FIELDS.filter((f) => !f.extra);                 // pronouns are nobody's missing homework
  const done = counted.filter((f) => (profile?.[f.key] || "").trim()).length;
  const percent = Math.round((done / counted.length) * 100);
  return (
    <>
      <section className="panel idcard">
        <Avatar big />
        <div>
          <h2>{profile?.call_me || profile?.name || "Hello there"}</h2>
          <p className="muted">{[profile?.work, profile?.city].filter(Boolean).join(" · ") || "Tell Slipstream a little about yourself."}</p>
          <div className="meter" role="meter" aria-valuenow={percent} aria-valuemin="0" aria-valuemax="100" aria-label="Profile completion"><i style={{ width: `${percent}%` }} /></div>
          <small>Profile {percent}% complete</small>
          <AvatarPicker />
        </div>
      </section>
      <Card title="About you">
        <Form initial={profile} fields={FIELDS} submitLabel="Save profile" />
        <GenderPick />
        <LanguagePick />
      </Card>
      <p className="muted">Your name, picture and language are the same on every device. How Slipstream answers and sounds is under <a className="link" href="#settings/assistant">Settings &gt; Assistant</a>.</p>
    </>
  );
}

export default function Profile() {
  return <Page title="Profile" sub={PROFILE_ABOUT}><ProfileBody /></Page>;
}
