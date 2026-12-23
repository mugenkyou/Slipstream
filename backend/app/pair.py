"""The home page (`/`) and phone pairing (`/pair`): scan the QR, the phone connects to this server.

The QR holds the address of THIS server (the PC's address on the hotspot, or the cloud address) and, when the owner is looking at
it, a code that works once and for five minutes (pairing.py). The page asks before it connects, and the device then gets a token
of its own. All paired devices talk to the same Slipstream and share its memory. The main access token is in none of this."""

from __future__ import annotations

import io
import json
import socket
from html import escape
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse, Response

from .config import settings
from . import pairing
from .origin_guard import owner_ok


def _lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))               # no packet is sent: this only picks the network card in use
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def base_url(request: Request) -> str:
    """The address another device should use to reach this server."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or f"localhost:{settings.port}"
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    name, _, port = host.partition(":")
    if name in {"localhost", "127.0.0.1", "0.0.0.0", "[::1]"}:
        host = f"{_lan_ip()}:{port or settings.port}"
    return f"{proto}://{host}"


def authed(request: Request) -> bool:
    """True when this request carries the main token (or the server has none). Only its holder may let another device in:
    a paired phone cannot, so disconnecting it is the end of it."""
    if not settings.app_token:
        return True
    return owner_ok(request.headers.get("x-equal-token") or request.query_params.get("token"))


def pair_url(request: Request) -> str:
    """What the QR holds. A code is included ONLY for the owner: the home page is public on a hosted server, so a QR with a
    code in it would let in anyone who opens the page."""
    url = base_url(request) + "/pair"
    return url + "?c=" + pairing.new_code() if settings.app_token and authed(request) else url


def qr_svg(text: str) -> str:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1,
                      error_correction=qrcode.constants.ERROR_CORRECT_M)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode("utf-8")
    return svg[svg.index("<svg"):]


def qr_response(request: Request) -> Response:
    return Response(qr_svg(pair_url(request)), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?'
         'family=Hanken+Grotesk:wght@400;500;600&family=Newsreader:opsz,wght@6..72,400;6..72,500&display=swap" rel="stylesheet">')

STYLE = """
:root{--bg:#fff;--ink:#0a0a0a;--muted:#6b6b6f;--line:#ececee;--soft:#f4f4f5;--serif:"Newsreader",Georgia,serif;--sans:"Hanken Grotesk",system-ui,sans-serif}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans)}
a{color:inherit}.btn{display:inline-block;padding:13px 20px;border-radius:12px;background:var(--ink);color:#fff;text-decoration:none;font-weight:500;border:1px solid var(--ink)}
.btn.ghost{background:#fff;color:var(--ink);border-color:var(--line)}
"""


def home_html(request: Request) -> str:
    link = pair_url(request)
    shown = base_url(request)
    tokq = f"?token={quote(settings.app_token)}" if settings.app_token and authed(request) else ""      # they sent it themselves
    qr = qr_svg(link)
    fresh = '<meta http-equiv="refresh" content="240">' if "?c=" in link else ""       # the code in the QR lasts five minutes
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Slipstream</title>{fresh}{FONTS}<style>{STYLE}
.wrap{{min-height:100vh;display:grid;grid-template-columns:1.15fr 1fr;gap:56px;align-items:center;max-width:1180px;margin:0 auto;padding:48px 32px}}
.mark{{display:flex;align-items:center;gap:12px;font-weight:600;letter-spacing:.02em}}
.logo{{width:34px;height:34px;border-radius:50%;border:1px solid var(--line);display:grid;place-items:center}}
.logo svg{{width:18px}}
h1{{font-family:var(--serif);font-weight:400;font-size:clamp(40px,5.2vw,68px);line-height:1.04;margin:28px 0 18px;letter-spacing:-.01em}}
.lead{{font-size:19px;line-height:1.5;color:var(--muted);max-width:30em;margin:0 0 28px}}
ul{{list-style:none;padding:0;margin:0 0 32px;display:grid;grid-template-columns:1fr 1fr;gap:10px 24px;max-width:34em}}
li{{padding:10px 0;border-top:1px solid var(--line);font-size:15px}}li b{{display:block;font-weight:600}}li span{{color:var(--muted)}}
.row{{display:flex;gap:12px;flex-wrap:wrap}}
.card{{border:1px solid var(--line);border-radius:24px;padding:32px;text-align:center}}
.card .qr{{width:min(340px,100%);margin:0 auto 18px}}.card .qr svg{{width:100%;height:auto;display:block}}
.card h2{{font-family:var(--serif);font-weight:400;font-size:28px;margin:0 0 6px}}
.card p{{margin:6px 0;color:var(--muted);font-size:15px}}.addr{{font-family:ui-monospace,Consolas,monospace;font-size:13px;background:var(--soft);padding:6px 10px;border-radius:8px;display:inline-block}}
footer{{margin-top:36px;color:var(--muted);font-size:13px}}
@media(max-width:860px){{.wrap{{grid-template-columns:1fr;gap:32px;padding:28px 20px}}ul{{grid-template-columns:1fr}}}}
</style></head><body><main class="wrap">
<section>
<div class="mark"><span class="logo"><svg viewBox="30 36 48 36"><path fill="#0a0a0a" d="M36,40h36v7H36zM36,51h36v7H36zM36,62h24v7H36z"/></svg></span>Slipstream</div>
<h1>One private agent for your phone and your PC.</h1>
<p class="lead">Speak in Telugu, Hindi or English. It remembers you, works on both devices, reads your mail and the news, and asks before it sends anything or moves money.</p>
<ul>
<li><b>Notification bar</b><span>Talk to it from any screen, see every step.</span></li>
<li><b>Memory</b><span>It knows you across days and devices.</span></li>
<li><b>Tools over MCP</b><span>Mail, web, Groww, calendar, phone and PC.</span></li>
<li><b>Your choice</b><span>Run on APIs or on your own server.</span></li>
</ul>
<div class="row"><a class="btn" href="/app2/{tokq}">Open on this PC</a><a class="btn ghost" href="/download/slipstream.apk">Android app</a></div>
<footer>Built by Sachin Patel</footer>
</section>
<section class="card">
<div class="qr">{qr}</div>
<h2>Scan to connect your phone</h2>
<p>Point your camera here. It joins this Slipstream and shares its memory.</p>
<p>Each code works once. For a second phone or laptop, reload this page.</p>
<p><span class="addr">{escape(shown)}</span></p>
</section></main></body></html>"""


def pair_html(request: Request, code: str) -> str:
    """The phone's side. Nothing is connected until the person presses a button, so a link preview cannot use the code up."""
    base = base_url(request)
    open_server = not settings.app_token
    if code or open_server:
        title, lead = "Connect this device?", f"""It will be able to use the Slipstream at <b>{escape(base)}</b>: chat with it, see its
memory and activity, and ask it to act on your devices. You can disconnect it any time on the PC, under Settings &gt; Desktop and devices."""
        steps = """<div class="step"><b>Use it in the browser</b><p>No install. Talk, type, and see steps and approvals.</p>
<button class="btn" data-go="web">Connect and open Slipstream</button></div>
<div class="step"><b>Use the Android app</b><p>Adds the microphone, phone control and the floating head.</p>
<button class="btn" data-go="app">I have the app: connect it</button><button class="btn ghost" data-go="apk">Download the app first</button></div>
<p id="note" role="status"></p>"""
    else:                                       # no valid code came with the link
        title, lead = "Scan a new code", f"""Codes work once and for five minutes, and this one is missing, used or too old. On the PC open Slipstream,
then Settings &gt; Desktop and devices, and scan the code shown there. This is the Slipstream at <b>{escape(base)}</b>."""
        steps = """<div class="step"><b>Or enter your access code</b><p>For a hosted Slipstream: type the code you were given.</p>
<form onsubmit="location.href='/app2/?token='+encodeURIComponent(this.c.value);return false">
<input name="c" type="password" autocomplete="off" aria-label="Access code" placeholder="Access code" style="width:100%;padding:12px;border:1px solid var(--line);border-radius:12px;font:inherit">
<button class="btn">Continue</button></form></div>"""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Connect to Slipstream</title>{FONTS}<style>{STYLE}
main{{max-width:520px;margin:0 auto;padding:36px 20px}}h1{{font-family:var(--serif);font-weight:400;font-size:36px;margin:0 0 8px}}
p{{color:var(--muted);line-height:1.5}}.step{{border:1px solid var(--line);border-radius:18px;padding:18px;margin:14px 0}}
.step b{{display:block;margin-bottom:4px;font-weight:600;color:var(--ink)}}.btn{{margin-top:10px;display:block;text-align:center;width:100%;font:inherit;font-weight:500;cursor:pointer}}
</style></head><body><main><h1>{title}</h1><p>{lead}</p>{steps}</main>
<script>
let token = {"''" if open_server else "null"};
const note = document.getElementById("note"), code = new URLSearchParams(location.search).get("c") || {_js(code)};
document.querySelectorAll("[data-go]").forEach((b) => b.onclick = async () => {{
  note.textContent = "Connecting…";
  try {{
    if (token === null) {{                       // once: the code is used up, both buttons then share the token
      const r = await fetch("/pair/redeem", {{ method: "POST", headers: {{ "content-type": "application/json" }}, body: JSON.stringify({{ code }}) }});
      if (!r.ok) throw new Error((await r.json().catch(() => ({{}}))).detail || "That did not work. Scan a new code on the PC.");
      token = (await r.json()).token;
      history.replaceState(null, "", "/pair");
    }}
    const q = encodeURIComponent(token);
    note.textContent = b.dataset.go === "app" ? "Connected. If the app did not open, install it first, then press the button again." : "Connected.";
    location.href = {{ web: "/app2/" + (token ? "?token=" + q : ""), apk: "/download/slipstream.apk" + (token ? "?token=" + q : ""),
      app: "slipstream://pair?server=" + encodeURIComponent({_js(base)}) + (token ? "&token=" + q : "") }}[b.dataset.go];
  }} catch (e) {{ note.textContent = e.message; }}
}});
</script></body></html>"""


def _js(value: str) -> str:
    return json.dumps(value).replace("<", "\\u003c")


def pair_page(request: Request) -> HTMLResponse:
    code = request.query_params.get("c") or ""
    if not pairing.code_ok(code):
        # an older link carries the main token itself: it still connects, but the device gets a token of its own
        code = pairing.new_code() if settings.app_token and owner_ok(request.query_params.get("t")) else ""
    return HTMLResponse(pair_html(request, code), headers={"Cache-Control": "no-store"})
