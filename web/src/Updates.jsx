import { useState } from "react";
import { api } from "./api.js";
import { Card, Status, ago, useApi } from "./ui.jsx";

const URL = "/api/v1/desktop/update";
const mb = (n) => `${Math.round(n / 1e6)} MB`;

// Updates of the installed app from GitHub (backend/app/updates.py). Two presses: one to download, one to install.
export function Updates() {
  const { data, reload } = useApi(URL, { every: 1500 });
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState("");
  const act = async (what) => {
    setProblem("");
    try { await api(`${URL}/${what}`, { method: "POST" }); } catch (e) { setProblem(e.message); }
    await reload();
  };
  const check = async () => { setChecking(true); await act("check"); setChecking(false); };
  if (!data) return null;
  const { latest, available, ready, stage, result } = data;
  const said = available ? `Slipstream ${latest.version} is available.` : data.checked ? "You’re up to date." : "Not checked yet.";
  return (
    <Card title="Updates" aside={<Status tone={available ? "on" : ""}>{available ? "Update available" : `Version ${data.version}`}</Status>}>
      <p role="status">{checking ? "Checking GitHub…" : data.installing ? "Installing. Slipstream closes and opens again by itself." : said}</p>
      <p className="muted">Installed: {data.version}.{latest ? ` Latest: ${latest.version}.` : ""}{data.checked ? ` Last checked ${ago(data.checked)}.` : ""}</p>
      {result && (result.ok ? <p className="okline" role="status">✓ Updated to {result.version}.</p>
        : <p className="err" role="alert">The update to {result.version} was not installed. You still have {data.version}, and your data was not changed. Try again, or <a className="link" href={data.page} target="_blank" rel="noreferrer">download it by hand</a>.</p>)}
      {available && latest.notes && <details className="more"><summary>What’s new in {latest.version}</summary><pre className="englog notes" tabIndex={0}>{latest.notes}</pre></details>}
      {stage && <div className="engjob">
        <span role="status">{stage === "checking" ? "Checking the file…" : `Downloading: ${mb(data.done)} of ${mb(data.total)}`}</span>
        <div className="meter" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax={data.total} aria-valuenow={data.done}><i style={{ width: `${(data.done / data.total) * 100}%` }} /></div>
        <button type="button" className="chip" onClick={() => act("cancel")}>Cancel</button>
      </div>}
      {ready && !data.installing && <p className="notice">Slipstream {ready.version} is downloaded and matches its checksum. {ready.signed ? "It is signed by its publisher." : "It is not code-signed, so Windows cannot confirm who made it."} Installing stops anything Slipstream is doing, closes it and opens the new version. Your settings, keys and memory stay.</p>}
      {(problem || data.error) && <p className="err" role="alert">{problem || data.error}</p>}
      {!data.installing && <div className="memrow">
        {ready && <button type="button" className="chip primary" onClick={() => act("install")}>Install and restart</button>}
        {available && !ready && !stage && (data.kind === "installed"
          ? <button type="button" className="chip primary" onClick={() => act("download")}>Download and install ({mb(latest.size)})</button>
          : <a className="chip primary" href={latest.page} target="_blank" rel="noreferrer">Open the download page</a>)}
        {!stage && <button type="button" className="chip" disabled={checking} onClick={check}>Check for updates</button>}
      </div>}
      {data.kind !== "installed" && <p className="muted">{data.kind === "portable" ? "This is the portable copy: replace its folder with the new one. Your data is kept elsewhere and stays." : "This copy runs from source: update it with git."}</p>}
    </Card>
  );
}
