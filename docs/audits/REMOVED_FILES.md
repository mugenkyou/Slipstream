# Removed Files & Legacy References

This document lists the demo videos, legacy media, pitch deck, and old branding references removed from Slipstream.

## Removed Media & Deck Files

| Removed path | Size | Reason |
|---|---|---|
| `docs/media/slipstream-demo-calculator-first.mp4` | 3.8 MB | Legacy demo video from before the Slipstream rebrand (originally `line-demo-calculator-first.mp4`) |
| `docs/media/slipstream-demo-youtube-premiere-calculator.mp4` | 4.2 MB | Legacy demo video from before the Slipstream rebrand (originally `line-demo-youtube-premiere-calculator.mp4`) |
| `docs/media/slipstream-motion.mp4` | 586 KB | Legacy motion/promo video (originally `line-motion.mp4`) |
| `docs/media/hero.gif` | 3.2 MB | Animated hero GIF recorded from the legacy demo video |
| `docs/Slipstream-old-pitch.pptx` | 2.3 MB | Legacy pitch deck (originally `docs/Line-old-pitch.pptx`) containing old branding (`Unequal`, `The Line`, `EQUAL AI BUILDERS '26`, previous author credit) |

Total removed: **~14.1 MB** across 5 files.

## Removed / Cleaned References

- **`README.md`**: Removed the embedded `hero.gif` image and all three `Watch:` video links.
- **`docs/index.html`**: Removed the `Watch the demo` link pointing to the deleted MP4.
- **`docs/OVERVIEW.md`**: Removed the link to `docs/Slipstream-old-pitch.pptx`.
- **`AGENTS.md`**:
  - Removed the old hosted demo URL (`https://44-243-106-87.sslip.io`) from the header and section 2.
  - Removed references to non-existent submission files (`slipstream_demo.mp4`, `Slipstream-slides.pdf/.pptx`, `Slipstream-process-deck.pdf/.pptx`) and the deleted `docs/Slipstream-old-pitch.pptx`.
  - Removed the old hackathon note on `OPENAI_API_KEY`.
- **`backend/eval/run_benchmark.py`**: Removed the `BUILDERS '26 "Voice AI for India"` reference from the module docstring.

## Earlier Rebrand & Removals

- All previous `Line` / `lineoss://` / `PHANTOMTONYT/line` branding, file names, API routes, JS bridges, environment variables, Docker users, CSS classes, wake words, and previous author/hackathon footers (`Suggala Sai Preetham`, `Equal AI BUILDERS '26`) were replaced with `Slipstream` / `slipstream://` / `mugenkyou/Slipstream` / `Sachin Patel`.
- The unrelated "LINE messaging app" FAQ entry was removed from `docs/FAQ.md` and `docs/index.html`.
- Repository git history was replaced with a single clean initial commit.

## Kept Intentionally

- **`docs/images/01-one-voice-every-device.png` – `04-floating-bubble.png`**: Visually inspected; they contain no `Line`, `Unequal`, `Equal`, or old author text.
- **`desktop/make_logo.py`**: Kept only because `desktop/orb.py` imports `mark` from it.
- **Technical identifiers**: Internal Android package/class names (`ai.equal.companion`, `EqualApp`, `Theme.Equal`), `X-Equal-*` HTTP headers, and the default SQLite filename `equal_companion.db` were left intact to avoid breaking Android builds or existing local databases.

## Removed Logos

- `docs/media/slipstream-logo-circle.png` (and removed its embed from `README.md`)
- `desktop/assets/slipstream.ico` (guarded `IconLocation` with `Test-Path` in `desktop/install_shortcuts.ps1`)
- `desktop/assets/slipstream.png`
- `desktop/assets/slipstream.svg`
