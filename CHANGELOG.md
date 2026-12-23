# Changelog

## Unreleased

## 1.0.0

First public Windows release. [Release notes](docs/releases/v1.0.0.md).

### Added
- Windows installer and portable ZIP, built and checked by GitHub Actions.
- Guided setup, one-click speech engines, one setting per screen, one-time phone pairing codes.
- Ask about your screen; close, snap, split, minimise and maximise app windows by name.
- Gemini support, including screen reading.
- Done, failed and unconfirmed outcomes for actions.
- A real-model computer-use benchmark and browser tests.
- Contributor, security and conduct guides, issue and pull request templates.

### Fixed
- Slipstream sometimes never finished quitting, which also blocked upgrades.
- Calculator typing, including when minimised, and its result is read back.
- Vision clicks landing in the wrong place with Gemini.
- Slipstream stopping itself with its own Esc presses.
- False "you moved the mouse" stops across two monitors.
- Gemini requests rejected (400) for multi-part commands, and very long waits.

### Changed
- The pilot checks each action and does not claim what it cannot see.
- Closing several windows asks first.
