# Open-source release readiness (20 December 2026)

**Verdict: ready for developers to clone and try. Not yet a finished public release:** see "Open items".

## Cleanup and documentation
- README gained: how it works, platforms, requirements, troubleshooting, development, roadmap, and honest safety limits.
- Added contributing, security, conduct and changelog files, issue and PR templates, Dependabot, `.editorconfig`, a docs index.
- The repository audit and removed-files list moved from the root to `docs/audits/`.
- Removed another product's logo from the website comparison. Comparison text and prices remain.

## Secrets and private data
- Scanned every object in Git history for common key formats: the only hits are made-up test values.
- `.env` was never committed. Staged files were checked for the actual local key values, personal paths and email: none found.
- This is a pattern scan, not a guarantee. Commit author details remain in history.

## Security
This was not a new full security review. Checked in this pass:
- The server listens on all interfaces by default (`HOST=0.0.0.0`) so a phone can pair; the API needs the access token.
  Set `HOST=127.0.0.1` to keep it on the PC. CORS allows any origin and relies on the token plus the origin check.
- PowerShell calls need approval.
- Known gaps are listed in [SECURITY.md](../../SECURITY.md), including the Android send gap.

## Dependencies
- `pip-audit`: backend has one known issue, `certifi 2025.11.12` (PYSEC-2026-4320), held back by the `growwapi` pin.
  Desktop requirements: none. `npm audit` in `web`: none.
- No upgrades were made.

## Tests and builds
| Check | Result |
|---|---|
| Windows, existing environment | 621 passed, 1 skipped |
| Linux, Docker, existing `slipstream-ci` image | 614 passed, 8 skipped |
| Ruff (both CI commands, Windows) | passed |
| Android `assembleDebug` | built (needs `ANDROID_HOME` or `android/local.properties`) |
| Website `docs/build.py` | 13 pages, local links resolve |

**Clean copy (same PC):** fresh virtual environment, `pip install`, `npm ci`, web build and backend start with no keys;
`/health` and `/app2/` answered. `install.ps1`, shortcuts and the Windows installer were **not** run, and no other PC was used.

**CI:** the workflow now builds the web app before tests. That change had not run when this was written.

## Support level
- **Main target:** Windows 11. **Development only:** Linux. **Untested:** Windows 10, macOS.
- **Early:** hands-free voice, computer use (last valid score 41 of 54, older code), Android app.
- **Planned:** self-hosted speech; agents of different people talking to each other.

## Excluded from the release
Left on disk, untouched, and listed in the local `.git/info/exclude` (which is not committed): `OpenUltron/` (another
project), `freefall/`, `stockimage/`, `da.png`, `r5.png`, `skydive.png`, `docs/integration/`, and three personal session
reports in `docs/`. The screenshots in `ss/` are left uncommitted for the owner to decide on.

## Open items
1. **Photo licences:** no source or licence is recorded for `docs/assets/photos/*.webp`. Confirm them or replace them.
2. **History:** making the repository public also publishes its history, including the media listed in
   [removed files](../audits/REMOVED_FILES.md). Visibility was not changed.
3. A full benchmark of the current code.
4. Install test on a second, clean Windows PC.
