# Slipstream Ubuntu migration report (22 December 2026)

## Summary
The existing Ubuntu app was copied into `ubuntu/` and renamed to Slipstream. Features, architecture, layout, colours and typography are unchanged. It has **not** been launched on a real Ubuntu desktop.

## Renamed
| Item | Now |
|---|---|
| Product name | Slipstream (platform: Slipstream Ubuntu) |
| Python package | `src/slipstream/` |
| Command | `slipstream` |
| Package and app ID | `slipstream-ubuntu` |
| Install folder | `/opt/slipstream-ubuntu` |
| Desktop entry, icon, window class, keyring service | `slipstream-ubuntu` |
| GNOME extension | `slipstream@slipstream-ubuntu` |
| D-Bus name | `org.slipstream.Shell` |
| Settings and data | `~/.config/slipstream`, `~/.local/share/slipstream` |
| Environment variables | `SLIPSTREAM_*` |
| Wake phrase | "Hey Slipstream" |
| MCP tools | `slipstream_*` |
| Bootstrap script | `scripts/get-slipstream.sh` |
| Claude plugin skill | `.claude-plugin/skills/slipstream-ubuntu/` |

## Interface changes
- Every window title, message, notification, prompt and launcher says Slipstream.
- One Slipstream icon replaces three separately drawn ones. In the tray it takes the colour of the current state.
- Messages about the `.env` file now show the real settings folder.

## Document changes
README (title, introduction, install, updating), setup and contributing instructions, changelog, licence and author fields (`mugenkyou`), and package metadata.

## Removed
- The old commands, wake phrases, environment variables, settings folder fallback and saved-key fallback.
- The old demo video, its thumbnail and player page, and an old download shim.

## Other changes
- `.gitignore`: a rule was also hiding `tests/voice/` on Windows.
- `.gitattributes`: keeps Linux line endings.
- New tests in `tests/test_own_name.py` for the wake phrase, self-protection and the tray icon.

## Behaviour differences
- Settings and keys from an earlier install under the old name are not carried over. The files stay on disk.
- MCP clients set up with the old tool names must be updated.
- Updates come from releases tagged `ubuntu-v<version>` in `mugenkyou/Slipstream`. None exists yet, so there is nothing to update from.

## Verification, in Ubuntu 24.04 containers
| Check | Result |
|---|---|
| Tests, Python 3.12 | 550 passed |
| Tests, Python 3.11 | passed |
| ruff and shellcheck | clean |
| Package job: build, install, reinstall, purge | passed |
| Release job, without publishing | passed |
| Installer job, as a normal user | passed |
| Desktop entry validation | valid |
| Main window, onboarding, settings, tray colours | rendered offscreen and inspected (before the old names were removed) |
| Dependency audit | fails on one Pillow advisory, see below |

The Wayland desktop job was not run.

## Not verified
A real desktop: GNOME, Wayland, mouse and keyboard control, tray, hotkeys, the extension, autostart, the microphone, the spoken wake phrase and a real model.

## Old names that remain
None. The Freefall credit remains in `THIRD_PARTY_NOTICES.md` and the README, because its MIT licence requires it.

## Before publishing
1. Test on a real Ubuntu desktop.
2. No release can be seen without signing in while the repository is private, so the update check and the `curl` bootstrapper cannot work.
3. CI runs from `.github/workflows/ubuntu-ci.yml` and `ubuntu-release.yml`. CodeQL and build attestation run only if the repository is public.
4. The dependency audit fails on a Pillow advisory (CVE-2026-137940) that has no fixed release yet. The app does not use the affected function (`ImageMath`).
