# Changelog

All notable changes to Direct Panel. Versions follow [Semantic Versioning](https://semver.org): `MAJOR.MINOR.PATCH`.
Only signed tags `vX.Y.Z` are releases; installs and the in-panel updater never install anything else.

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
- `direct-panel restore` could leave a decrypted copy in a temporary folder.

## [5.1.0] - 2026-12-11
### Security
- Updates are superuser-only.
- The updater installs only SSH-signed `vX.Y.Z` tags of the official repository whose signed SHA-256 tree checksum matches and whose tag equals `VERSION`; downgrades are refused; arbitrary repository/branch input removed.
- A release whose `docker-compose.yml` asks for privileged mode, host namespaces, extra capabilities, devices or mounts outside the install folder is refused.
- The update request folder is owned by the panel user only (no more world-writable `1777`); requests are checked for owner, mode and exact schema.
- The one-line installer verifies the release signature and checksum before running anything.

## [5.0.0.2] and earlier
WhatsApp/Telegram template builder with phone preview, server AI for replies/analytics/studio, Instagram-only inbox, one-click versioned updates, Studio video editor, analytics, CRM, campaign builder, WhatsApp mirror. (Pre-signed-release history; four-part numbers were used then.)

[5.5.1]: https://github.com/babak021/testagram/releases/tag/v5.5.1
[5.5.0]: https://github.com/babak021/testagram/releases/tag/v5.5.0
[5.4.0]: https://github.com/babak021/testagram/releases/tag/v5.4.0
[5.3.0]: https://github.com/babak021/testagram/releases/tag/v5.3.0
[5.2.0]: https://github.com/babak021/testagram/releases/tag/v5.2.0
[5.1.0]: https://github.com/babak021/testagram/releases/tag/v5.1.0
