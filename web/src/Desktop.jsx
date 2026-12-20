import { useEffect, useState } from "react";
import { BASE, TOKEN, api } from "./api.js";
import { Card } from "./ui.jsx";

// Settings > Desktop and devices for the Windows app (first-run setup is in Onboarding.jsx). It uses /api/v1/desktop, which answers only on
// the computer that runs Slipstream; a phone or another browser gets nothing and sees neither.
export function useDesktop(every = 4000) {
  const [state, setState] = useState(undefined);        // undefined = not known yet, null = not on this computer
  const [connected, setConnected] = useState(true);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try { const s = await api("/api/v1/desktop"); if (alive) { setState(s); setConnected(true); } }
      catch { if (alive) { setState((s) => s ?? null); setConnected(false); } }
    };
    load();
    const timer = setInterval(load, every);
    window.addEventListener("slipstream:desktop", load);
    return () => { alive = false; clearInterval(timer); window.removeEventListener("slipstream:desktop", load); };
  }, [every]);
  return [state, connected];
}

export const change = async (body) => {
  await api("/api/v1/desktop", { method: "PUT", body: JSON.stringify(body) });
  window.dispatchEvent(new Event("slipstream:desktop"));
};

const Line = ({ ok, name, children, optional }) => (
  <div className="row">
    <span aria-hidden="true">{ok ? "✓" : optional ? "○" : "!"}</span>
    <span><strong>{name}{optional ? <span className="keypill">optional</span> : null}</strong><small>{children}</small></span>
  </div>
);

export function DesktopCard() {
  const [d, connected] = useDesktop();
  const [error, setError] = useState("");
  if (!d || !d.shell) return null;
  const run = (p) => { setError(""); p.catch((e) => setError(String(e.message || e))); };
  const command = (cmd) => run(api("/api/v1/desktop/command", { method: "POST", body: JSON.stringify({ cmd }) }));
  const qr = `${BASE}/api/v1/pair/qr.svg${TOKEN ? `?token=${encodeURIComponent(TOKEN)}` : ""}`;
  return (
    <Card title="Desktop app" aside={<small className="muted">This PC · version {d.version}</small>}>
      <Line ok={connected} name="Slipstream">{connected ? "Running." : "Not responding. It restarts by itself."}</Line>
      <Line ok={d.llm.length > 0} optional name="AI service">{d.llm.length ? "Set up." : "Not connected. Add one under AI and models."}</Line>
      <Line ok={d.voice} optional name="Voice">{d.voice ? "Set up." : "Not set up. You can type instead."}</Line>
      <Line ok={d.pc_control === "ready"} optional name="Controlling apps">{d.pc_control === "ready" ? "Ready." : d.pc_control === "starting" ? "Starting (the first start downloads it)." : "Not available. Apps and links still open."}</Line>
      {d.autostart.supported && (
        <label className="row"><input type="checkbox" checked={d.autostart.enabled} onChange={(e) => run(change({ autostart: e.target.checked }))} />
          <span><strong>Start Slipstream when I sign in to Windows</strong>
            <small>{d.autostart.blocked ? "Switched off in Windows (Task Manager or Settings > Apps > Startup). Tick this to switch it back on." : "Starts quietly in the system tray."}</small></span></label>)}
      <label className="row"><input type="checkbox" checked={d.lan} onChange={(e) => run(change({ lan: e.target.checked }))} />
        <span><strong>Let my Android phone connect</strong><small>Devices on your Wi-Fi can reach this PC. Changing this restarts Slipstream for a few seconds.</small></span></label>
      {d.lan && <div className="row"><img src={qr} alt="QR code to pair your phone" width="160" height="160" /><small>Scan with your phone on the same Wi-Fi, VPN off, then tap “Open Slipstream”.</small></div>}
      <p className="muted">To update or repair, run the newest Slipstream installer: your keys, memory and settings are kept. They are stored in {d.data_dir}</p>
      <div className="actions">
        <button className="chip" onClick={() => command("restart")}>Restart Slipstream</button>
        <button className="chip" onClick={() => command("quit")}>Quit Slipstream</button>
      </div>
      {error && <p className="keymsg bad">{error}</p>}
    </Card>
  );
}
