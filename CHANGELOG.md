# Changelog

## Unreleased

### Added
- Ask about your screen; close, snap, split, minimise and maximise app windows by name.
- Gemini support, including screen reading.
- Done, failed and unconfirmed outcomes for actions.
- A real-model computer-use benchmark and browser tests.
- Contributor, security and conduct guides, issue and pull request templates.

### Fixed
- Calculator typing, including when minimised, and its result is read back.
- Vision clicks landing in the wrong place with Gemini.
- Slipstream stopping itself with its own Esc presses.
- False "you moved the mouse" stops across two monitors.
- Gemini requests rejected (400) for multi-part commands, and very long waits.

### Changed
- The pilot checks each action and does not claim what it cannot see.
- Closing several windows asks first.
