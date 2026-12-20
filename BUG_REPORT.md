# Slipstream bug report: repository audit (20 December 2026)

This is a **partial audit**. The fixes below are in the local working tree and were committed and pushed afterwards (3b5c204).
The Dynamic Island and voice code were not changed.

## Fixed

| # | Severity | Problem and cause | Fix | Files |
|---|---|---|---|---|
| 1 | High | A link supplied by the model went to Windows unchecked, so a file path could run a program | Only `http` and `https` links open | `backend/app/slipstream.py` |
| 2 | High | A public web page could redirect Slipstream to addresses on the PC or local network, because only the first address was checked | Every redirect is checked; carrier NAT addresses also count as private | `backend/app/webintel.py`, `logos.py`, `agents/research_agent.py` |
| 3 | Low | An access token sent in a web address would be written to the request log | The token is masked | `backend/app/origin_guard.py`, `main.py` |
| 4 | Low | The token comparison could leak timing | Constant-time comparison | `backend/app/origin_guard.py`, `main.py` |
| 5 | Bug | A step label ignored the site name it was given (the same dictionary key appeared twice) | One key, with a fallback to the URL | `backend/app/brands.py` |
| 6 | Layout | At phone width, Memory facts were squeezed into a narrow column | The text keeps the row and the buttons wrap below it | `web/src/pages.css` |
| 7 | Layout | At phone width, the Insights period buttons were cut off | The control moves to its own line | `web/src/pages.css` |
| 8 | Bug | Memory's **Ask** button did nothing when the box was empty | The button is disabled | `web/src/pages/Memory.jsx` |

`AGENTS.md` now says that `PC_CONTROL=0` does not stop the built-in "open an app or folder" commands.

Fixes 1, 2, 3, 4 and 5 have regression tests in `backend/tests/test_hardening.py`. Fixes 6, 7 and 8 have no automated test.

## Test results

| Check | Result |
|---|---|
| Backend tests, five parallel parts: `python -m pytest -q -p no:cacheprovider <part>` | 492 passed, 1 skipped |
| `ruff check --isolated --select E9,F63,F7,F82 app tests eval ../desktop` | Passed |
| `npm run build` in `web/` | Passed |
| Live server with a random `APP_TOKEN` | No token: 401. Right token: 200. Token in the log: 0 times |
| Layout: 14 routes, 1366 and 390 px, light and dark | No clipping or overflow found. Console errors came only from the 403s the test simulated |
| Button clicks | 1366 px, light theme, main content area only, desktop controls blocked |
| Model answering an approval card for the user | Covered by existing tests |

A stricter lint run also reported unused imports, unused variables and similar. Those were left.

## Open

| Severity | Item | Notes |
|---|---|---|
| Needs review | Pillow 12.3 has known vulnerabilities (`pip-audit`) | Fixed in 13.0, which does not install with the current requirements |
| Needs review | `certifi` is flagged by `pip-audit` | It is not listed directly in `backend/requirements.txt` |
| High (npm rating) | `zod` advisory | The fix is a major version. The web app never imports it |
| Moderate (npm rating) | `@hono/node-server` advisory | The fix is a major version. The web app never imports it or `hono` |
| By design | With no `APP_TOKEN` and the phone connection on, anyone on the local network can use the server | Documented in `AGENTS.md` |
| Low | An address that changes between the check and the fetch could still get through (DNS rebinding) | Not fixed |

## Not reviewed

- Each agent and MCP tool
- Database, migrations and memory integrity
- Desktop startup, shutdown and recovery
- Installer and packaging
- Android, including links opened on the phone
- Deployment scripts and performance
- Real accounts and a clean install

## Before the fixes take effect

The web fixes are already in `web/dist`. The backend fixes need a Slipstream restart.

---

# Second pass: security remediation

The first pass above is commit `b3c48bc` and everything below is commit `3b5c204`; both are pushed.
The working branch is `website-v2` (same history as `origin/main`); `main` is checked out in another folder.

## Fixed

| Severity | Problem | Fix |
|---|---|---|
| Critical | DNS rebinding: a name could be checked as public and then connected as private | `backend/app/safehttp.py` resolves inside the connection and dials only the validated address. TLS name and Host stay the hostname. Any private answer refuses the name. Redirects capped at 5, size and time capped, environment proxies ignored |
| Critical | With no `APP_TOKEN` the server was open to the local network | A token is made on first start, stored in `DATA_DIR/token` (DPAPI on Windows), and required. Keys can still only be changed on the PC itself with a generated token |
| High | The browser agent could be steered to `file://` and `chrome://` addresses | Only `http` and `https` |
| High | Pillow 12.3.0 vulnerabilities | `browser-use` 1.0.7 to 1.0.12, Pillow 13 |
| High | Vite and esbuild advisories | Vite 6.4.6 |
| Moderate | `zod`, `hono`, `@hono/node-server` advisories | Removed: nothing imported them |

| High | A link like `/app2/?api=<address>` made the web app send the access token to that address | The parameter is removed |
| High | After a service restart, a paired phone could have changed API keys (introduced during this pass, fixed before commit) | A generated token is recognised by comparing it with the saved one |
| Bug | With a token required, the pairing QR in Settings, file links, `/setup` and the bar's browser link would have opened signed out | They carry the token |

## Behaviour changes to know about

- A phone or browser paired without an access code must be paired again (scan the QR inside the app).
- A browser opened by hand shows a sign-in message. `python -m app.authkey` (from `backend/`) opens it signed in.
- Scripts and external MCP clients must send `X-Equal-Token`.
- **Quit Slipstream completely from the tray and start it again.** The running app holds no token; if only its service restarts, the bar gets refused.
- Fetching web pages now ignores proxy and certificate settings from the environment (`HTTPS_PROXY`, `SSL_CERT_FILE`), so it fails behind a corporate proxy.
- The access-code box on `/pair` and the token field in the Android app cannot be filled by hand, because the token is never shown. Pair by scanning the QR.
- Your existing `backend/.venv` still has the old packages: close Slipstream, then run
  `backend\.venv\Scripts\python -m pip install -r backend\requirements.txt`.

## Still open

- `certifi` 2025.11.12 (PYSEC-2026-4320): `growwapi` 1.5.0, the latest release, requires `certifi<2026`. Its bundle still trusts a root whose intermediate keys are compromised. Making Groww an optional install would let certifi be upgraded.
- `pip` 24.0 and `setuptools` 65.5.0 are flagged too: they are the tools Python 3.11.9 puts in a new environment, not application packages.
- The browser agent (off by default) and the desktop browser can still visit local network pages. Chromium does its own DNS, so the address pinning does not apply to them.
- Android was not built or run. It already sends the token it receives when pairing.
- Voice processes read the same token; they were not run.
- MCP and specialist agents: the tool risk table covers all 53 registered tools and unlisted ones need approval. Individual agents were only checked for their approval gates, not audited in full.
- The request for this pass arrived cut off in section 5 ("Verify user approval applies only to"). The rest was not received.

## Test results (second pass)

| Check | Result |
|---|---|
| Backend tests, your environment (old packages), five parallel parts, final run | 527 passed, 1 skipped |
| Backend tests, fresh Python 3.11 environment with the new requirements (before the last three fixes) | 526 passed, 1 skipped |
| Desktop app's own service start, stop and start | Connected both times with the same token |
| `ruff check --isolated --select E9,F63,F7,F82 app tests eval ../desktop` | Passed |
| `npm run build`, `npm audit` | Passed, 0 vulnerabilities |
| `pip-audit`, fresh environment | 3 packages flagged: `certifi`, `pip`, `setuptools` |
| Live server with no token configured | No token: 401. Saved token: 200. Signed-in web app and bar: no 401s. Token in logs: 0 |

Not run: the installer and packaged builds, Android, the voice processes, a real browser-agent task, CI.
