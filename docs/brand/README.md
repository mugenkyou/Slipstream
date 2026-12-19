# Slipstream brand

![Slipstream identity at a glance](Slipstream-final-board.png)

The Slipstream character is a sharp pointer with a face. Its top-left tip is the mouse hotspot, so the logo can work
as the cursor itself. Only the eyes, colour and rings change with its mood; the shape never does.

## Where the files are

| Files | Folder |
|---|---|
| Logos (symbol, horizontal and stacked, for light and dark backgrounds) | `docs/brand/logo/` |
| Colours as data | `docs/brand/brand-tokens.json` (its asset paths are the original kit's) |
| App and tray icons, cursors, companion avatars | `desktop/assets/` |
| Avatars and cursors used by the bar and splash | `backend/app/static/brand/` |
| Header logo of the web app | `web/public/brand/` |

## Moods

| Mood | Eyes | Colour | Ring |
|---|---|---|---|
| Idle | sharp almond eyes | cobalt | none |
| Listening | wide open | cobalt | 3 cyan rings, pulsing |
| Thinking | glance up | cobalt | dashed orbit, spinning |
| Working | focused squint | cobalt | cyan progress arc |
| Paused | closed lines | grey | grey ring |
| Error | crossed | red | red ring, one shake |
| Done | happy ^ ^ | cobalt | green rings |

## Colours

| Name | Hex |
|---|---|
| Cobalt (main) | #3D6BFF |
| Deep cobalt (shadow facet) | #1D34C9 |
| Slipstream cyan (blades, rings) | #27C2FF |
| Midnight (background) | #0A0E24 |
| Ice (eyes, light background) | #F4F8FF |
| Done | #2FD08A |
| Error | #FF3550 |
| Paused | #8A93B8 |

## Rules

- Keep the tip pointing to the top-left; never rotate or mirror the character.
- Don't add gradients, outlines or shadows to the logo. The cursors are the only exception: a white outline keeps them
  visible on any background.
- Minimum size 16 px. The eyes disappear below about 24 px, but the shape still reads.
- Use cobalt on midnight for dark UI, and the cobalt symbol directly on light UI.

## Notes

- Wordmark: Inter Display Bold Italic (SIL Open Font License), converted to outlines.
- The app's copies of the two animated cursors leave out the 128 px image: Windows would not load them with it.
- Get a professional trademark search before registering the logo.
