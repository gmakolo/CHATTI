# Shared conversation timers — current implementation

This report supersedes the earlier 5/30/60-second choices in `RECEIPTS_UPGRADE.md`.

## Timer behavior

| Conversation choice | New-message rule |
| --- | --- |
| Delete Immediately After Viewing | No deadline until the intended recipient acknowledges actual visibility; the message becomes expired immediately at `read_at`. |
| Delete After 24 Hours | `expires_at = timestamp + 24 hours`, independent of delivery/read time. |
| Delete After 30 Days | `expires_at = timestamp + 30 days`, independent of delivery/read time. |
| Delete Off | No automatic expiration for newly sent messages. |

The four choices appear in the conversation privacy controls. Both participants can save a timer, and a persisted system notice describes who changed it and the resulting rule. The other participant can keep it enabled or choose another mode. Repeating the current choice does not produce duplicate notices. Optimistic version checks reject conflicting stale changes, returning the authoritative timer. Socket events update both interfaces immediately.

**Save applies to existing and new messages in the conversation.** Immediate mode expires already viewed messages and arms unread messages for recipient viewing. Day-based modes recompute deadlines from original sending timestamps, so older messages can expire immediately. Off cancels pending timers on unexpired messages. Expired content is never restored. System notices and unrelated conversations are preserved. Keep enabled confirms the existing setting without reapplying it.

The shared timer applies to direct-conversation text, stickers, photos and polls, including forwarded supported messages and status replies sent into a direct conversation. It overrides the old sender-specific personal retention choice, which remains stored for data preservation but no longer silently sets direct-chat timers. Settings links users to the shared conversation controls.

Read acknowledgements only cover explicitly identified incoming messages visible in a focused, visible tab, after 800 ms of visibility. Loaded photos and image stickers are required before acknowledging them. Delivery, sender actions, room membership and background tabs do not establish viewing. An immediate-view acknowledgement commits `read_at` and `expires_at`, then broadcasts removal to both clients. The cleanup sweep removes expired message rows and private photo files. Backend media, poll, edit, forward and history/search paths deny or omit expired content before cleanup.

## Persistence and migration

The existing additive schema migration adds nullable `conversation_setting.mode` and backfills prior shared enabled states to `seen`, otherwise `off`. It retains the old `seconds` column rather than rebuilding tables or deleting data. Message deadlines and after-viewing flags already use persistent columns.

Backup before applying the mode migration: `instance/backups/chatti-before-timer-modes-20261029-213813.db`.

At migration time, all **13 users, 11 friendships and 21 messages** were preserved. Re-running migration made no additional schema changes. These counts reflect the live database at that time; fixture tests used separate databases.

## Actual tests

- **20 backend integration tests passed**: twelve conversation/receipt/timer tests plus eight signup/authentication tests.
- Both direct-message directions, all four modes, activation/keep/change notices, repeated-action suppression, conflict rejection, invalid mode and authorization checks passed.
- Text, sticker, photo and poll deadlines were verified against sending time for 24 hours and 30 days. Viewing did not move those deadlines. Immediate-view expiration matched `read_at` exactly.
- Switching Off stopped pending timers on unexpired messages and kept newly sent messages without a deadline; already expired messages stayed inaccessible. Unrelated conversation messages, accounts, friendships and system notices were preserved.
- A controlled backend clock advanced past each timed deadline. Expired media returned 404; history cleanup removed only expired content. Mode backfill, repeated migration and database reopen were tested.
- **Two authenticated Edge browser sessions passed** the immediate/24-hour/30-day/Off flow. Read receipts synchronized and survived refresh; immediate content stayed while the recipient was unfocused and disappeared only after viewing; notifications and Keep enabled reached both users.
- The isolated fixture server's test-only clock accelerated 24 hours and 30 days. Both browsers removed expired text and photos; direct expired-photo requests returned 404; ordinary messages remained after switching Off and refreshing. The clock-advance endpoint exists only in `tests/browser_server.py`, not in the application.
- The fixture server was stopped and restarted with an active 30-day setting. Fresh sign-ins for both accounts recovered that setting and read receipts; expired messages remained absent.
- Browser signup correction tests passed again. No JavaScript page errors were reported in the signup, timer or app smoke runs.
- All seven main application pages rendered in both Light and Dark modes, highlighted their active navigation section, and fit a 390 px viewport without horizontal overflow. Settings appearance controls and Logout were exercised. Inbox filtering, relocated chat settings, stale frontend snapshots and privacy-panel sizing passed.
- Desktop/mobile chat and signup screenshots and selected main-page screenshots were rendered and visually reviewed. Styling is consolidated in `static/studio.css`, using Rose Pink and Midnight Plum with a new navigation rail, inbox, conversation header and composer.

## Files changed

- `app.py`: four-mode shared setting, additive migration/backfill, send-time retention selection, immediate-view expiration, persistent notices and protected expiration paths; signup and authentication fixes are documented separately.
- `templates/chat.html`: four-mode controls, synchronized state, visibility acknowledgements, client expiration and redesigned conversation layout.
- `templates/settings.html`: one clear explanation/link to shared conversation timers; removes conflicting sender-only timer controls.
- `templates/chats.html`, `templates/base.html`, `static/studio.css`: inbox/navigation redesign, mobile viewport, local Socket.IO and consolidated branding/accessibility styles.
- Signup/login/reset templates and their tests: see `SIGNUP_FIX.md`.
- `tests/test_conversation_receipts.py`: mode, receipt, expiration, migration and preservation coverage.
- `tests/browser_receipts.cjs`, `tests/browser_persistence.cjs`, `tests/browser_layout.cjs`, `tests/browser_app_smoke.cjs`, `tests/browser_server.py`: two-account browser flows, time simulation, restart persistence, layout and app smoke checks.

## Reproduction

```powershell
venv/Scripts/python.exe -m unittest discover -s tests -v
venv/Scripts/python.exe tests/browser_server.py instance/receipt-browser-qa
```

In another terminal, with Playwright available (or `CHATTI_PLAYWRIGHT_PATH` pointing at it):

```powershell
node tests/browser_receipts.cjs
node tests/browser_layout.cjs
node tests/browser_signup.cjs
node tests/browser_app_smoke.cjs
```

For restart verification, save a timer, restart the same fixture server, and run `tests/browser_persistence.cjs` with `EXPECT_TIMER` matching the saved mode (`off` by default).

## Limits and remaining coverage

The timer controls currently cover direct conversations; group conversations retain their existing behavior. Headless Edge required explicit focus emulation because isolated contexts both report focused. Native mobile devices and real OS sleep/background behavior have not been tested. Day-based expiration was tested with accelerated clocks rather than waiting real days. Reusable sticker-library assets remain available independently of an expired sticker message. Existing downloaded copies cannot be revoked. Multi-worker Socket.IO coordination retains the application's existing single-process limitation.

The app-wide smoke tests do not claim every unrelated control has received a complete interaction audit; friend-request/blocking/archive/reaction flows beyond the existing tests remain broader regression scope.

## Save-timer follow-up

The live conversation was saved as `30d`, so saving did not imply immediate removal of existing history. The UI now confirms the exact saved behavior after a successful Save, including that day-based options do not delete immediately. Existing messages keep their original rule.

A reconnect edge case was also repaired: visible-message acknowledgements buffered while disconnected could arrive before the conversation room was rejoined and be rejected. The server now acknowledges a completed join, and the client retries visible unread messages after that acknowledgement. A two-account browser test explicitly disconnects the recipient, queues a viewing acknowledgement, reconnects, and verifies immediate removal from both chats. All 18 backend tests and the four-mode browser flow passed again, with no JavaScript page errors.

Changed in this follow-up: `app.py`, `templates/chat.html`, `tests/browser_receipts.cjs`, and this report.

## Applying Save to existing messages (latest behavior)

At the user's request, Save now applies the selected timer to existing messages in that conversation, even when saving the same selected mode again. Existing messages already viewed by their recipient expire on Save in immediate mode. Unread messages wait for recipient viewing. Day-based deadlines use original sending time, and Off cancels unexpired pending timers without restoring expired content. Keep enabled does not reapply rules. No startup sweep changes unrelated history; application happens when a participant explicitly saves.

The response and real-time event include updated deadlines and expired IDs so both participants immediately update existing bubbles and cancel obsolete browser timers. System notifications remain excluded. No schema migration was needed for this follow-up.

Files changed: `app.py`, `templates/chat.html`, `tests/test_conversation_receipts.py`, `tests/browser_receipts.cjs`, `tests/browser_existing_timers.cjs`, and this report. The new two-account browser test covers existing viewed/unread messages, saving 24-hour and 30-day rules after clock advancement, refresh, Off, and preserved system notices. The backend suite now passes 20 tests.

## Privacy panel dismissal

The Conversation Privacy controls now close after a successful Save (including an unchanged selection). A header Privacy button reopens them with the saved choice. Failed saves leave the controls open. This only changes panel visibility, not message-expiration rules.

Changed: `templates/chat.html`, `static/studio.css`, browser mode-selection helpers, and `tests/browser_privacy_panel.cjs`. Focused browser checks passed for close-on-success, reopen-with-saved-mode, and stay-open-on-error, with no JavaScript errors.
