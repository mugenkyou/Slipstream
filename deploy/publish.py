"""Upload and start the private Slipstream stack on an already provisioned EC2 VM."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
from pathlib import Path
import secrets
import subprocess
import tarfile
import time

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "backend" / "data" / "ec2"
MANIFEST = (
    "backend/.dockerignore", "backend/Dockerfile", "backend/Dockerfile.voice",
    "backend/requirements.txt", "backend/requirements-voice.txt", "backend/voice_agent.py",
    "backend/app", "backend/eval/results", "deploy/.dockerignore", "deploy/Dockerfile.mem0",
    "deploy/mem0_service.py", "deploy/compose.yaml", "deploy/livekit.yaml", "deploy/Caddyfile", "web/dist",
)


def bundle_filter(member: tarfile.TarInfo) -> tarfile.TarInfo | None:
    parts = Path(member.name).parts
    if "__pycache__" in parts or any(x.startswith(".env") for x in parts):
        return None
    return member


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, type=ipaddress.IPv4Address)
    parser.add_argument("--region", choices=("us-west-2", "us-east-1"), default="us-west-2")
    parser.add_argument("--key", type=Path, default=STATE / "slipstream-operator")
    parser.add_argument("--domain", default="", help="serve on ports 80 and 443 with HTTPS under this name (for example 1-2-3-4.sslip.io)")
    parser.add_argument("--rotate-token", action="store_true", help="make a new access token: every device that had the old one is signed out")
    parser.add_argument("--tester", action="append", default=[], metavar="NAME",
                        help="give NAME their own private copy (own data, own link and token); repeat the flag for more people")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is unavailable in the saved application settings.")
    if not (ROOT / "web" / "dist" / "index.html").is_file():
        raise SystemExit("Build App 2 with npm run build in web before deploying.")
    STATE.mkdir(parents=True, exist_ok=True)
    state_file = STATE / "connection.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    if state.get("host") != str(args.host):
        state = {"host": str(args.host), "region": args.region, "app_token": secrets.token_hex(32),
                 "mem0_token": secrets.token_hex(32), "livekit_secret": secrets.token_hex(32)}
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

    if args.rotate_token and state.get("host") == str(args.host):
        state["app_token"] = secrets.token_hex(32)
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print("Access token rotated: every device must connect again.", flush=True)
    if args.domain:                                # the owner's one-click link (with the token; gitignored, never share it)
        (STATE / "Slipstream Cloud (public).url").write_text(
            "[InternetShortcut]" + chr(10) + "URL=https://" + args.domain + "/?token=" + state["app_token"] + chr(10), encoding="utf-8")
    # One private copy per tester (see testers.py): remembered across deploys so adding a person never removes another.
    import testers as tester_tools
    state.setdefault("testers", {})
    for name in args.tester:
        state["testers"].setdefault(tester_tools.slug(name), secrets.token_hex(24))
    if args.tester:
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
    names = sorted(state["testers"]) if args.domain else []
    known = STATE / "known_hosts"
    target = f"ec2-user@{args.host}"
    options = ["-F", os.devnull, "-i", str(args.key.resolve()), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
               "-o", "StrictHostKeyChecking=accept-new", "-o", f'UserKnownHostsFile="{known.resolve().as_posix()}"']
    ssh = ["ssh", *options, target]
    for _ in range(18):
        status = subprocess.run([*ssh, "true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if status.returncode == 0:
            break
        time.sleep(5)
    else:
        raise SystemExit("SSH did not become available from this workstation.")

    subprocess.run([*ssh, "cloud-init status --wait && docker compose version"], check=True)
    bundle = STATE / "slipstream-cloud.tar.gz"
    with tarfile.open(bundle, "w:gz") as archive:
        for path in MANIFEST:
            archive.add(ROOT / path, arcname=path, filter=bundle_filter)
        if names:
            compose_text, caddy_text = tester_tools.render(names, args.domain, (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8"))
            for arcname, text in (("deploy/compose.testers.yaml", compose_text), ("deploy/Caddyfile", caddy_text)):
                generated = STATE / arcname.split("/")[-1]
                generated.write_text(text, encoding="utf-8")
                archive.add(generated, arcname=arcname)
    subprocess.run(["scp", *options, str(bundle), target + ":slipstream-cloud.tar.gz"], check=True)
    subprocess.run([*ssh, "mkdir -p ~/slipstream && tar -xzf ~/slipstream-cloud.tar.gz -C ~/slipstream"], check=True)

    # Only send the app runtime settings. AWS CLI credentials stay on the workstation.
    variables = {
        "AWS_REGION": args.region, "APP_TOKEN": state["app_token"], "MEM0_TOKEN": state["mem0_token"],
        "LIVEKIT_API_KEY": "slipstream", "LIVEKIT_API_SECRET": state["livekit_secret"],
        "OPENAI_API_KEY": os.environ["OPENAI_API_KEY"],
        "OPENAI_FAST_MODEL": os.getenv("OPENAI_FAST_MODEL", "gpt-6-luna"),
        "VOICE_LIVE_ENABLED": "0", "LIVEKIT_PUBLIC_URL": "ws://127.0.0.1:17880",
    }
    for name in names:
        variables[tester_tools.env_name(name)] = state["testers"][name]
    if args.domain:
        variables["APP_DOMAIN"] = args.domain
        variables["LIVEKIT_DOMAIN"] = "livekit." + args.domain
        variables["PUBLIC_BASE_URL"] = "https://" + args.domain
    if os.getenv("TAVILY_API_KEY"):
        variables["TAVILY_API_KEY"] = os.environ["TAVILY_API_KEY"]
    if os.getenv("VOICE_PROVIDER", "").lower() == "sarvam":
        if not os.getenv("SARVAM_API_KEY"):
            raise SystemExit("Sarvam voice is selected but SARVAM_API_KEY is unavailable.")
        variables.update(VOICE_PROVIDER="sarvam", SARVAM_API_KEY=os.environ["SARVAM_API_KEY"])
        for key in ("SARVAM_STT_MODEL", "SARVAM_STT_MODE", "SARVAM_TTS_MODEL", "SARVAM_TTS_SPEAKER"):
            if os.getenv(key):
                variables[key] = os.environ[key]
    if any("\n" in value or "\r" in value or "'" in value for value in variables.values()):
        raise SystemExit("A deployment setting contains an unsupported character.")
    dotenv = "".join(f"{key}='{value}'\n" for key, value in variables.items()).encode()
    subprocess.run([*ssh, "cd ~/slipstream && umask 077 && cat > deploy/stack.env.tmp && mv deploy/stack.env.tmp deploy/stack.env"],
                   input=dotenv, check=True)

    compose = "docker compose --progress plain --env-file deploy/stack.env -f deploy/compose.yaml --profile live" + (" --profile public" if args.domain else "") + (" -f deploy/compose.testers.yaml" if names else "")
    up = f"{compose} up -d --build --wait"
    subprocess.run([*ssh, f"cd ~/slipstream && ({up} > ~/slipstream-deploy.log 2>&1 || "
                    "{ tail -60 ~/slipstream-deploy.log; exit 1; }) && " + f"{compose} ps"], check=True)
    if args.domain:                                # a replaced Caddyfile is not seen by the running gateway: recreate it (certificates are kept)
        subprocess.run([*ssh, f"cd ~/slipstream && {compose} up -d --force-recreate --no-deps gateway"], check=True)
    subprocess.run([*ssh, "curl --fail --silent http://127.0.0.1:8080/health"], check=True)
    if names:                                      # one link per person, with their own token: local file, gitignored, send each person only theirs
        links = STATE / "Tester links.txt"
        links.write_text("".join(f"{n}: https://{tester_tools.host(n, args.domain)}/?token={state['testers'][n]}\n" for n in names), encoding="utf-8")
        print(f"\nTester links (one private copy each) are in {links}", flush=True)
    print("\nThe stack is reachable from the VM. Workstation access settings are saved locally.", flush=True)


if __name__ == "__main__":
    main()
