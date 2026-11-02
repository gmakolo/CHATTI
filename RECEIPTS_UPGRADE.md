# Read receipts and Delete After Viewing upgrade

> Historical report: the current four timer modes, changed Off behavior, consolidated design, and latest test results are documented in [TIMER_MODES.md](TIMER_MODES.md).

Implemented in the existing Flask/Socket.IO application. Direct conversations support text, stickers, photos, and polls.

## Behavior

- One grey tick means saved/sent; two grey ticks mean the recipient has a connected client; two teal ticks mean viewed. Both participants see the same message receipt. Receipt timestamps remain on each message with its receiver ID.
- Connecting or joining a conversation never marks it read. The frontend acknowledges incoming messages after 800 ms of visibility in a focused, visible tab. Photos and image stickers must finish loading first. Sender acknowledgements and acknowledgements for other conversations are rejected.
- Delete After Viewing is a shared setting with 5, 30, or 60 seconds of viewing time. It starts off; old personal `seen` preferences do not silently activate it. Other personal time-based retention choices continue working.
- Activation applies to new messages from either participant. The timer starts after the recipient's viewing acknowledgement. Either participant can keep it on or turn it off. Turning it off cancels unexpired, pending view-based expiration. Already expired content stays expired.
- Settings use a canonical participant pair, a unique database constraint, and optimistic version checks. Stale changes return HTTP 409 and the authoritative setting. Repeated actions do not duplicate system notices. Keep-enabled confirmation is recorded once per setting change.
- Persisted system notices explain activation, confirmation, and deactivation. Socket events update both users immediately. Reconnection resynchronizes settings and receipts.
- Expired photos and polls are denied at backend endpoints even before the cleanup sweep. Photo responses use `private, no-store`; cleanup removes expired private photo files. Expired messages cannot be edited or forwarded. Forwarded photos receive independent private files and lifetimes.
- Direct receipts are always shared to satisfy the requested consistent statuses; the old personal receipt checkbox has been replaced with an explanation.
- The Socket.IO client is served locally, eliminating the observed external-CDN failure.
- Chat styling uses ink/amethyst surfaces, champagne privacy accents, teal read ticks, responsive controls, and visible keyboard focus. Saved chat colors continue to work.

## Migration and preservation

The existing additive `ensure_schema()` migration creates `conversation_setting`; no existing table is rebuilt. Startup and `python migrate_db.py` remain supported.

The real local database was backed up to `instance/backups/chatti-before-receipts-20261029-211423.db`. Migration preserved all 12 users, 10 friendships, and 14 messages. The migration was rerun successfully without additional changes. QA used separate databases and two fixture accounts; it did not add test accounts to the real database.

## Actual verification

- Eight Python integration tests passed using Flask HTTP clients and two authenticated Socket.IO clients against isolated SQLite databases.
- Covered sent/delivered/read in both directions; both clients receiving read events; sender read spoofing rejection; refresh persistence; activation, keep, off, duplicate suppression; stale writes; authorization; invalid expiration; legacy preferences; additive migration repeatability; photo, sticker and poll viewing; expired media/poll access; expired forwarding rejection; cleanup and unrelated data preservation; account deletion removes only that account’s conversation settings.
- Two isolated Edge browser sessions passed real-time receipt, page reload, enable/keep/off notifications, shared settings, unread-message preservation beyond the selected interval, expiration in both interfaces, and ordinary-message preservation. No JavaScript page errors occurred.
- The QA server was stopped and restarted. Fresh sign-ins for both fixture accounts confirmed persisted read receipts and disabled settings, with expired content still absent.
- Desktop (1440 px) and mobile-width (390 px) screenshots were rendered and inspected in dark and light modes. Layout checks passed for privacy-panel clipping and horizontal overflow; a stale frontend setting snapshot was also rejected. Screenshots are under `instance/receipt-browser-qa/`.
- Headless Edge reports both isolated contexts focused. The background-focus check therefore explicitly emulates `document.hasFocus()`. Native mobile browsers and real OS background/sleep behavior have not been tested.

## Running tests

```powershell
venv/Scripts/python.exe -m unittest discover -s tests -v
```

For optional browser QA, install Playwright and Edge, or point `CHATTI_PLAYWRIGHT_PATH` at an existing Playwright package. Start the isolated fixture server in one terminal:

```powershell
venv/Scripts/python.exe tests/browser_server.py instance/receipt-browser-qa
```

Then run:

```powershell
node tests/browser_receipts.cjs
node tests/browser_layout.cjs
```

Stop and restart that fixture server against the same directory, then run:

```powershell
node tests/browser_persistence.cjs
```

The scripts use port 5059 and fixture accounts only. The regular application still uses its existing database and startup command. Restart the running application to load the upgrade.

## Limits

The application retains its existing single-process Socket.IO presence/room design; multi-worker deployment would require shared Socket.IO coordination. Viewing is a client visibility acknowledgement, not proof a person understood the content. Reusable sticker-library assets remain available independently of expired sticker messages. Existing copied/downloaded media cannot be revoked.

## Files changed

| File | Purpose |
| --- | --- |
| `app.py` | Shared setting model/routes, explicit viewing receipts, expiration, protected media/polls, account cleanup, isolated test configuration, premium default chat theme. |
| `templates/chat.html` | Privacy controls, persistent system notices, receipts for both participants, visibility acknowledgements, timers and real-time updates. |
| `templates/settings.html` | Replace personal after-seen control and receipt checkbox with accurate shared-setting explanations. |
| `templates/base.html` | Local Socket.IO asset and mobile viewport declaration. |
| `static/style.css` | Premium palette, privacy controls, readable receipts, responsive layout and focus states. |
| `static/socket.io.min.js`, `static/socket.io.LICENSE.txt` | Existing Socket.IO client version vendored locally with its license. |
| `tests/test_conversation_receipts.py` | Eight isolated backend integration tests. |
| `tests/browser_server.py` | Isolated two-account QA fixture server. |
| `tests/browser_receipts.cjs` | Two-session receipt, settings and expiration browser checks. |
| `tests/browser_persistence.cjs` | Fresh-login checks after a server restart. |
| `tests/browser_layout.cjs` | Stale frontend snapshots, responsive layout and screenshots. |
| `RECEIPTS_UPGRADE.md` | Behavior, migration evidence, test results, reproduction instructions and limitations. |
