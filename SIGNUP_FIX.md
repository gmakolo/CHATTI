# Signup validation fix

## Implemented behavior

- Signup validates username, email and password separately, with errors associated with the corresponding input through labels, `aria-describedby` and `aria-invalid`.
- New passwords accept 8–128 Unicode characters, including spaces and symbols. Passwords are never trimmed or silently truncated. The requirements are visible before submission.
- Normal browser submissions use the existing `/signup` route through fetch. Validation failures preserve every typed input, including the password, in the existing browser form. Username suggestions remain usable after backend duplicate-name errors.
- Without JavaScript, failed POSTs render the same signup form with the exact submitted username and email. Passwords are deliberately never echoed into response HTML, URLs, sessions, or flashes.
- Availability checks happen on the backend before insertion. Existing case-insensitive database uniqueness enforcement remains in place; a concurrent uniqueness failure rolls back and returns a relevant field error.
- Login no longer rejects passwords over 8 characters. Login does not apply the new signup minimum to existing accounts. Existing 6-character passwords continue to authenticate against their original hashes.
- Reset-password and Settings password-change flows use the same new password policy. Existing hashes, accounts, friendships, and messages are not migrated or reset.
- The shared password visibility toggle still works. The obsolete global 8-character JavaScript limiter has been removed.

## Files changed for authentication

- `app.py`: password policy; signup errors and retained non-secret form values; JSON form responses; duplicate-account race handling; login compatibility; reset/change-password policy text.
- `templates/signup.html`: accessible field errors, preserved username/email, asynchronous correction flow, password requirements and suggestions.
- `templates/base.html`: remove obsolete password limiter; load the consolidated UI stylesheet.
- `templates/login.html`, `templates/complete_account.html`: remove obsolete limiter attributes/messages.
- `templates/reset_password.html`, `templates/settings.html`: remove old 6-or-8-character restrictions and explain the current policy.
- `static/studio.css`: signup form styling and consolidated shared redesign styles. The redesign is kept in one dedicated stylesheet instead of adding further overrides to the legacy stylesheet.
- `tests/test_signup.py`, `tests/browser_signup.cjs`: regression coverage.

The continuing UI changes also update `templates/chat.html`, `templates/chats.html` and the default chat-theme colors in `app.py`. Navigation, inbox search, conversation header, privacy controls, composer, and signup now have a visibly different layout. The shared redesign follows Rose Pink and Midnight Plum branding from the attached brief.

## Actual test results

`venv/Scripts/python.exe -m unittest discover -s tests -v`: **18 tests passed**, comprising eight signup/authentication tests and ten receipt/expiration/timer regression tests.

Signup cases covered short/long passwords; invalid email; case-insensitive duplicate username/email; independent errors for all fields; non-secret values preserved on server rejection; successful corrected resubmission; lengths 8, 9, long passphrases, 128 characters and Unicode passwords; exact hash verification without truncation; legacy 6-character login with unchanged hash; reset-password compatibility; and a simulated concurrent uniqueness violation.

`tests/browser_signup.cjs`: **passed** short-password, long-password, invalid-email, duplicate-username and duplicate-email correction flows; all typed inputs remained intact. The 129-character input remained 129 characters. Show/hide continued working. Corrected signup and subsequent long-password login succeeded. No JavaScript page errors occurred. Mobile signup had no horizontal overflow.

The browser tests used isolated fixture data, not the real CHATTI account database. Signup desktop/error and mobile screenshots were rendered and visually reviewed under `instance/receipt-browser-qa/`.

## Remaining scope

Native mobile devices have not been tested. The attached app-wide design brief includes broader interaction audits; the signup tests above do not establish that every unrelated application control has been regression-tested. See `RECEIPTS_UPGRADE.md` for earlier receipt, expiration, persistence and UI checks.
