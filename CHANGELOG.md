# Changelog

## Unreleased

## 1.0.1

[Release notes](docs/releases/v1.0.1.md).

### Added
- Settings > About: check GitHub for a new version, download it, and install it when you say so.
- "Keep Slipstream Island running": choose whether the bar stays when the main window is closed.
- A search box in Settings.
- Call it "Pilot" or "Slipstream", with or without "Hey". The name, the greeting and "Slipstream" can be changed in setup and Settings, and "Test my name" teaches it how the name sounds from you.
- Setup offers to download the Whisper voice model, and continues the download after a restart.
- "Allow screen reading" is a switch in setup and Settings > AI and models. It is off until you turn it on.

### Changed
- Whisper is the default speech engine. An engine you already chose stays.
- Choosing English now means English only: speech is never translated or taken as another language, and answers are in English.

### Fixed
- Links and browser tasks always use the Windows default browser, in a window you can see, and say why when they cannot.
- The wake phrase keeps listening by itself: after a request, while minimised or hidden, after a restart, and after a microphone comes back.
- The bar opens again from the main window at the first press, and minimising no longer closes the window.
- Scroll bars follow the theme, and the microphone button says what is wrong.
- When Slipstream cannot look at your screen, it says which part is missing.
- A failed or cancelled upgrade puts the previous version back.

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
