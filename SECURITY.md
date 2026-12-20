# Security

Slipstream can operate your computer, so please report problems privately.

## Reporting

Use GitHub's **Security → Report a vulnerability** on this repository. If that is not available, open an issue that says
only that you have a security report, with no details, and a maintainer will arrange a private channel.

Include the version or commit, the steps, and what an attacker gains. Do not include real keys or personal data.

## What it can access

- Your screen (only with `VISION_CLOUD=1`, and pictures go to your model provider), keyboard, mouse and windows.
- Files, settings and PowerShell through the PC tools, with approval for changes.
- Mail, calendar and accounts you connect with your own keys.

## Protections

Approvals that only your tap resolves; unknown tools treated as destructive; access token on the API; origin checks;
redirect and private-address checks on web fetches; secrets masked in logs; Esc twice, mouse movement or Stop to halt.

## Known limits

- Send and buy buttons are recognised by name; an unusual one can be missed.
- On Android, typing into a field also presses the keyboard's action key, which can send a message without approval.
- Text in web pages and mail is treated as untrusted, but prompt injection cannot be ruled out.
- A screenshot cannot be redacted: whatever is visible is sent when you ask about the screen.
- Keys saved in the app are stored on your PC; protect your user account.

Only the latest commit on `main` is supported.
