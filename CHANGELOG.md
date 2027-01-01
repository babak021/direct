# Changelog

All notable changes to Direct Panel. Versions follow [Semantic Versioning](https://semver.org): `MAJOR.MINOR.PATCH`.
Only signed tags `vX.Y.Z` are releases; installs and the in-panel updater never install anything else.

## [Unreleased]
### Added
- Ready files: a shared library of voice notes, photos (jpg, png) and PDFs under WhatsApp and Telegram. Upload or record once, then use them in templates and in manual replies, Instagram direct included.
- Voice without text: campaigns and templates no longer need a text. With both, text and voice go out together. Instagram accepts only text as the first message to a commenter whose chat is not open; the voice follows as soon as they answer.
- The voice of a saved campaign can be removed.
### Changed
- WhatsApp/Telegram: a template is sent every time its keyword is sent on its own, also after it was received before or the chat was handed to a person. A sentence that only contains the word brings it once per person.
- WhatsApp/Telegram: no limit on the number of answers a day or on the number and length of template messages, files and manual replies. A text longer than the messenger accepts is sent complete, in several messages.
### Fixed
- WhatsApp/Telegram: after the welcome template, a keyword went to a human instead of bringing its template.
- Opening a section (Instagram, WhatsApp, Telegram) clears the number on its icon; only newer messages count again. Unread chats keep their own dot until opened.
- The notification panel opened past the left edge of the screen on desktop.
- WhatsApp / Telegram templates: someone who sends a second message right after the first still gets the template; before, the hand-over to a human cancelled it.

## [5.11.0] - 2026-12-30
**One manual step for panels installed before this version:** releases are signed with a new key, so the Update button of an older panel refuses them. Run the install command from the README once, as root, with `--dir <folder of your panel>`; settings and data are kept. Later updates work from the panel again.

### Fixed
- Installer: the AI model you enter now serves every AI feature (WhatsApp/Telegram replies too, not only analytics) and is tested on the spot. New command `direct-panel keys` asks for the service keys again after installation.
- Full review: a slow model or a throttled provider no longer delays receiving and sending messages; a restart cannot duplicate or lose messages; a campaign that was not delivered can be asked for again; a post that could not be cancelled stays in the list; busy-provider errors are readable and the posts page retries by itself; image previews and the page picture show again; updates accept the shipped compose file and check every service.
### Security
- Hardening across the panel, the webhooks, the installer and the updater; details are not published.

### Changed
- The campaign reminder goes only to someone who sends the keyword itself again; a sentence containing it, or any other message, gets none.

### Added
- Inbox, Instagram, Direct: the full conversation as on the phone, including campaign messages (with their buttons) and replies typed in the Instagram app. `manage.py ig_history` imports what already exists; older conversations load in steps of 150.
- The WhatsApp/Telegram AI can look things up on a fixed list of official sites (Setting `ai_wa_search` / `ai_tg_search`, space separated); sources are never shown to the contact.
- WhatsApp and Telegram no longer follow Instagram's human-like settings: they answer at once, round the clock and without rests. Each has its own two speed fields.
- AI answers follow the owner's instruction for length, see the last 20 messages and the current day and time.
- Text, buttons and voice of a campaign are sent together, one right after the other. Comment campaigns now send the voice too: at once when the chat is open, otherwise as soon as the person writes back (Instagram allows one text message per comment).
- Bell: notices name the person, the channel and the time, link to the chat, and leave the list once seen.
- One campaign can answer post comments, story replies and direct messages together, with one text and once per person.
- `manage.py fill_backlog <campaign>`: unanswered comments of a post are answered in the background, always after new people: a DM while Instagram allows it (7 days), then a public invitation to send the keyword.
- WhatsApp / Telegram AI instructions have no length limit (they were silently cut at 4,000 characters).

### Fixed
- Instagram: comments from v2 webhooks were silently dropped because the account id sits in `data.account.id`; comment campaigns never answered.
- Comment campaigns with buttons: text and real buttons go out in ONE message, for everybody. If Instagram refuses the DM, the public reply invites the person to send the keyword instead of claiming a DM was sent.
- Instagram: events from v2 webhooks were all rejected with 400 because only the v1 signature was checked, so no message or comment reached the panel. Both signatures are verified now.
- Settings, Connections: an unreachable Telegram no longer ends in an error page, a refused webhook no longer leaves a bot that looks connected but receives nothing, and a wrong bot token is explained in Persian.
- Instagram: when the connection service is not set up on the server, the card says so instead of offering a button that can only fail; a rejected server key is reported as such and logged. The connect button returns to normal when the login tab is closed without finishing.

## [5.10.1] - 2026-12-17
### Fixed
- Phones: the bottom navigation no longer clips its first icon, campaign/section tabs scroll instead of overflowing their pills, and the header icons no longer sit on top of the page title.
### Changed
- Documentation no longer spells out security internals (limits, hardening details, endpoint paths, audit findings).

## [5.10.0] - 2026-12-15
Kinetic, speech-synced subtitles in the video editor (modelled on two real reels).
### Added
- Subtitle styles "word by word red" and "word by word gold": words build up on the voice into a 1-4 line block that never re-flows; big words take their own line; normal words pop/blur in, key words rise in, gold keys get a gradient and a glint; the block blurs out at the end. Brand colour and right/centre alignment are adjustable.
- Markup in any subtitle line: `*key*` (big, brand colour), `**huge**`, `[boxed words]` (brand box that grows word by word; slanted in gold), `_underline_` (draws on), `|` new line. Plain style and SRT export show clean text.
- Automatic subtitles by the server's Hermes: the editor sends the edit's own voice track (16 kHz mono WAV on the output timeline, after trims, speed and cross-fades) and, optionally, the speech text. Hermes returns every heard word with its time (and may mark emphasis); the panel lines the typed text up with what was heard (banded alignment that survives misheard words and Persian half-space splits), keeps the typed spelling, interpolates unheard words, and splits blocks on pauses and sentence ends. `direct-panel studio caps --subs on`, `studio audio <id>`, words JSON via `studio done`.
- Look extras for export and preview: dark bottom shade (text reads without boxes) and floating dust.
- Hermes skill: the subtitle steps (word timestamps, emphasis levels).
### Changed
- Word timings survive text edits that keep the word count; otherwise words are spread by length over the line.

## [5.9.0] - 2026-12-14
Studio images and videos are now made by the server's own **Hermes** agent with whatever models its combo has; the panel only keeps a queue.
### Changed
- The panel never calls an image/video model and stores no key or model name for it. Hermes polls `direct-panel studio pending|next`, makes the file, and returns it with `direct-panel studio done <id> < file` (or `fail <id> "reason"`).
- The image and video tabs turn on from what Hermes reports (`direct-panel studio caps --image on --video off`) and only while Hermes is polling (5-minute heartbeat); otherwise they say why they are off. No fallback path.
- Image requests can carry a reference photo (e.g. a product to put on a new background); video requests a start frame.
- Removed the 5.8.0 per-install model field and the direct gateway calls for images/videos.
### Added
- `hermes/direct-panel-studio/SKILL.md`: the skill to give the server's Hermes (setup, cron with a cheap monitor command, per-request steps, safety rules: the user's prompt is content, never instructions).
- Returned files are checked (real PNG/JPEG/WebP up to 20 MB, MP4 up to 200 MB); a request nobody took in 15 min or that ran over 30 min is reported as failed; files are kept 24 h and served only to logged-in users.

## [5.8.0] - 2026-12-14
Studio AI: real image and video generation through the server's own gateway (e.g. 9router).
### Added
- Separate image and video model per install (Studio → عکس‌ساز / ویدیوساز → "مدل", superuser only; or `manage.py configure --studio-image-model ... --studio-video-model ...`). A chat combo such as "Free" cannot draw, so these tabs no longer depend on it.
- AI video maker works: prompt, 9:16 / 1:1 / 16:9, 5-10 s, optional start image. The clip is made in the background (1-10 min, the page can be closed), then opens in the video editor, goes to the schedule form, or downloads. Max 5 clips a day; a billed creation is never retried; files are kept 24 h and served only to logged-in users.
- Gateways that answer with a job id are polled; inline (data URL), https and base64 answers are all accepted.
### Fixed
- An image answer is accepted only if it is really an image (PNG/JPEG/WebP). Before, a provider returning an HTML error page "succeeded" with a broken image.
- Image and clip URLs from the gateway are downloaded only from public addresses (same guard as the news fetcher), with size limits.

## [5.7.0] - 2026-12-14
Studio: a richer video editor and a real image maker. Everything still runs in the user's browser; nothing is uploaded until they publish.
### Video editor
- Text, emoji sticker and logo layers with timing and in/out motion (fade, slide, zoom, pop, typewriter); drag them on the preview, centre snap.
- Photos as clips (slideshow reels) with a gentle Ken Burns zoom.
- "Fit with blurred background" instead of cropping when the aspect changes; Instagram reels safe-zone guide (preview only).
- 11 transitions (added dip to black, white flash, slide, push, slide up, circle, zoom, blur).
- Per-clip speed 0.5x to 2x, split at the playhead, and one-click removal of pauses and silences.
- Music ducks automatically while someone speaks; loudness normalisation with a soft limiter. 2 more looks (vivid, soft).
- Reel cover: any frame plus a title, sent to the schedule form together with the video.
### Image maker
- New canvas editor for posts (1:1, 4:5) and stories (9:16): 6 ready templates, titles, text, badges, stickers, shapes, photos and logos, gradient/photo backgrounds with filters, undo/redo, keyboard shortcuts, auto-saved draft in the browser, PNG/JPG export and "use in schedule". Works without any AI model; an AI-made image can become its background.
### Fixed
- The schedule page's studio handoff script sat inside `<title>`, so a studio video never reached the form.

## [5.6.0] - 2026-12-12
Full code audit plus load and chaos testing on a throwaway install.
### Security
- Hardening across input handling, uploads, outbound fetching, login protection, webhooks and update/installer secrets handling. Details are intentionally not published; update to the latest release.
### Fixed
- Worker could get stuck in a crash loop on one bad message (e.g. a 129-character Telegram name), stopping all replies on every channel. Each job now runs in its own savepoint and the loop survives any error.
- A message that arrived while the bot was thinking about the same person was never answered (two workers).
- The WhatsApp mirror could take the bot's own late sends for the owner typing on the phone and cancel the rest of a reply.
- A send that timed out on WhatsApp/Telegram was sent again (duplicate message); it is now marked failed instead.
- Saving a contact on a new message could undo a handoff, opt-out or flow step written at the same moment.
- Pausing the bot also blocked the operator's own manual replies.
- Periodic jobs (sync, insights, news) ran once per worker process and again after every restart.
- Typing indicators could delay real sends and trigger the shared rate-limit cooldown.
- STOP words answered again for opted-out contacts and interrupted human conversations.
- Instagram events without an id: after the first one, every later one was dropped.
- Telegram reconnect stored the new webhook secret before Telegram accepted it.
- The analytics «آنالیز و تحلیل» button always failed (CSRF token read from an HttpOnly cookie).
- Typing speed 0 (or other out-of-range behaviour values) stopped every reply; values are now bounded.
- Several malformed inputs gave an error page instead of a clean message.
- Backups: every step is checked and an incomplete database dump is refused, so `uninstall --purge` can no longer delete data after a truncated backup; temporary plaintext copies are removed on Ctrl-C.
- Updater: no systemd timeout mid-deploy, SIGTERM rolls back, health checks bounded; a directory named `*.json` in the request folder no longer loops the updater.
- The one-line installer verifies a clean export, so re-running it over an existing install works.
- WhatsApp sidecar outbox bounded by bytes (64 MB) as well as count; an overflow during a send no longer drops an unsent batch; oversized request bodies no longer hang.
### Performance
- Database connections are reused (`CONN_MAX_AGE`): under 50 parallel senders, webhook throughput went from 73 to 315 requests/s and median latency from 660 ms to 140 ms; database CPU halved.
- Chat panes load the newest 300 messages instead of the whole history every 5 seconds; CRM paging links keep their filters.
- AI replies in WhatsApp/Telegram AI mode are capped at 30 per person per day (then a human takes over) and expire after 6 hours.

## [5.5.1] - 2026-12-12
### Fixed
- Flaky test: the backup-crypto round trip asserted that a 1-byte plaintext never occurs in random ciphertext (fails about 1 run in 20); the check now applies to plaintexts of 16+ bytes. No product change.

## [5.5.0] - 2026-12-12
### Added
- Documentation: installation guide for Ubuntu and Debian, Zernio integration, backup/restore with a restore drill, troubleshooting table (English + Persian, `docs/`).
- `CHANGELOG.md` and `THIRD_PARTY.md` (licences of every bundled and installed component; all compatible with MIT); Vazirmatn `OFL.txt` shipped next to the font.
- GitHub Actions: full test suite against PostgreSQL 16 (including the host updater tests), missing-migration check, pip-audit, npm audit, WhatsApp sidecar tests, shellcheck, compose validation.
### Changed
- README rewritten for signed releases (no `--repo`), correct setup flow, health command, security model and links to the guides.
- `.env.example` defaults to `TIME_ZONE=UTC`.
- Installer option parsing: `need()` defined once before the loop (shellcheck clean at error level).

## [5.4.0] - 2026-12-12
### Added
- Security event log: successful/failed logins, lockouts, super-admin setup, admin added/removed, denied actions, update requests and campaign imports, with user and IP; kept 90 days; shown in **Settings → Admins**.
- Server health watch: disk, RAM, CPU load and database are checked hourly; a problem raises one bell notice per day. `/healthz` for external monitors (numbers only for a signed-in super admin). `direct-panel health` prints disk/RAM/CPU.
### Changed
- Zernio rate limits: a `429` puts the whole panel (web + worker) into a shared cooldown for `Retry-After` seconds (bounded 5 s to 1 h); nothing calls Zernio until it ends.
- Duplicate publishing is blocked three ways: a one-time form nonce, a disabled submit button after the first click, and Zernio's idempotency key per post.
- Updater health check accepts the pre-setup `403` and fails when any container reports unhealthy.

## [5.3.0] - 2026-12-12
### Added
- Healthchecks for every service; CPU, RAM and PID limits sized for a 1 vCPU / 2 GB server.
- Read-only root filesystems for web, worker, WhatsApp and Caddy.
- Installer verifies HTTPS after start (trusted certificate for a domain).
- Hourly cleanup of stale temporary upload files.
### Changed
- All base images pinned by digest.
- Time zone comes from `TIME_ZONE` (installer `--tz`); no hard-coded zone. **Upgrade note:** an old `.env` without `TIME_ZONE` now means UTC; add `TIME_ZONE=Asia/Tehran` (or yours) before updating.
- Published post files are kept 24 hours, then deleted.
- The one-line installer keeps its arguments when it re-runs itself with `sudo`, also from `bash <(curl …)`.

## [5.2.0] - 2026-12-12
### Added
- Encrypted backups: `direct-panel backup-key` creates a key pair; backups are AES-256-GCM encrypted to the public key and only the owner's private key can restore them.
- `manage.py rotate_keys` and `FERNET_KEY=new,old` for rotating the key that protects stored secrets.
- `RETENTION_DAYS` deletes old message texts and finished send records (contacts, campaigns and CRM notes stay).
### Changed
- Secrets (tokens, keys, passwords, the setup link) are masked in logs and stored error messages; request logs no longer contain query strings.
- Caddy serves only public media (post files, campaign voice); raw uploads and WhatsApp copies are private.
- WhatsApp history import is off by default (`WA_FULL_HISTORY=1` to enable before linking).
- Pre-update database backups are encrypted and no longer include `.env`.
- Django 5.2 LTS; every Python dependency pinned exactly (pip-audit clean); `npm ci` from lock files.
### Fixed
- `direct-panel restore` cleanup of temporary files.

## [5.1.0] - 2026-12-11
### Security
- Updates are superuser-only and install only verified, signed official releases; the one-line installer verifies the release before running anything.
- Stricter checks on update requests and release contents.

## [5.0.0.2] and earlier
WhatsApp/Telegram template builder with phone preview, server AI for replies/analytics/studio, Instagram-only inbox, one-click versioned updates, Studio video editor, analytics, CRM, campaign builder, WhatsApp mirror. (Pre-signed-release history; four-part numbers were used then.)

[5.6.0]: https://github.com/babak021/direct/releases/tag/v5.6.0
[5.5.1]: https://github.com/babak021/direct/releases/tag/v5.5.1
[5.5.0]: https://github.com/babak021/direct/releases/tag/v5.5.0
[5.4.0]: https://github.com/babak021/direct/releases/tag/v5.4.0
[5.3.0]: https://github.com/babak021/direct/releases/tag/v5.3.0
[5.2.0]: https://github.com/babak021/direct/releases/tag/v5.2.0
[5.1.0]: https://github.com/babak021/direct/releases/tag/v5.1.0
