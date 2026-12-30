<div align="center">

# Direct Panel &nbsp;·&nbsp; پنل دایرکت

**Self-hosted auto-reply, inbox, scheduling, CRM and analytics for Instagram, WhatsApp and Telegram.**
**پنل خودمیزبان پاسخ خودکار، صندوق پیام، زمان‌بندی، مشتریان و آنالیز برای اینستاگرام، واتس‌اپ و تلگرام.**

[![tests](https://github.com/babak021/direct/actions/workflows/tests.yml/badge.svg)](https://github.com/babak021/direct/actions/workflows/tests.yml) [![release](https://img.shields.io/github/v/tag/babak021/direct?label=release&sort=semver)](CHANGELOG.md) [![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![CodeQL](https://github.com/babak021/direct/actions/workflows/codeql.yml/badge.svg)](https://github.com/babak021/direct/security/code-scanning) [![Security policy](https://img.shields.io/badge/security-policy-2EA44F?style=flat-square)](SECURITY.md)

[English](#english) &nbsp;|&nbsp; [فارسی](#فارسی) &nbsp;|&nbsp; Docs: [Install](docs/install.md) · [Zernio](docs/zernio.md) · [Backup](docs/backup.md) · [Troubleshooting](docs/troubleshooting.md) · [Changelog](CHANGELOG.md)

<a href="https://babak021.github.io/direct/"><img src="docs/screenshots/dashboard-light.webp" width="49%" alt="Dashboard light"></a> <a href="https://babak021.github.io/direct/"><img src="docs/screenshots/dashboard-dark.webp" width="49%" alt="Dashboard dark"></a>

### [▶ Live demo · نسخهٔ نمایشی آنلاین](https://babak021.github.io/direct/)
<sub>The real panel, rendered with fictional data (a made-up coffee shop): click through every page, switch light/dark, try the video editor and image maker in your browser. Nothing is sent anywhere. · همان پنل واقعی با داده‌های ساختگی؛ همهٔ صفحه‌ها، حالت تیره/روشن و ادیتور ویدیو و عکس‌ساز را امتحان کنید.</sub>

</div>

---

<a id="english"></a>

# English

## What it is

One panel, one server, your data. Humans-like auto replies (typing delays, rest periods, work hours), a unified inbox, campaign builder with multi-step flows, a **WhatsApp mirror that matches the phone exactly**, scheduling for posts/reels/stories, a built-in browser video editor, a small CRM and Instagram analytics. Persian RTL interface with light and dark themes.

| Area | What you get |
|---|---|
| Campaigns | Post-comment, story and direct campaigns; keywords, buttons, multi-step flows, follow gate, voice messages, timers |
| Inbox | Instagram (direct / story / comment), WhatsApp, Telegram; manual replies pause the bot for that chat |
| WhatsApp | Exact two-way mirror: history, messages typed on the phone, ticks, edits, deletions |
| Scheduling | Posts, carousels, reels, stories and trial reels with cover and exact time |
| Studio | Video editor (kinetic word-by-word subtitles synced to the voice, filters, transitions, layers) and image maker; both run in your browser, nothing is rendered on the server. Optional AI image/video/subtitles through your own Hermes |
| Customers | Stages, contact info, tags, notes, follow-up dates, statistics (no invoices on purpose) |
| Analytics | Reach, engagement, health score, best times, optional AI report |
| Safety | Login protection, encrypted stored keys, encrypted backups, signed updates |
| Operations | One-line install, in-panel update from GitHub with automatic rollback, one-file backup/restore |

## Requirements

- A Linux server: **Ubuntu 22.04 / 24.04 or Debian 12** (tested), **1 vCPU, 2 GB RAM, 5 GB free disk**, x86_64 or arm64, root or a sudo user, ports **80 and 443** free (443 may be another port: `--https-port`).
- A **domain** pointing to the server (A record). A bare IP also works but gets a self-signed certificate, so Instagram/Telegram webhooks will not reach it.
- Everything else (Docker, Compose, git, rsync …) is installed for you.

## Keys you may be asked for

All are optional at install time. Telegram is connected in **Settings → Connections**; the Zernio key and the AI gateway are set by the server owner on the server, by the installer or later with `direct-panel keys`, never in the panel. The repository ships without any key, account or address: yours are asked for during installation and stay on your server.

| Key | Used for | Where to get it |
|---|---|---|
| **Zernio API key** | Instagram messaging, comments, publishing, analytics | https://zernio.com → API keys |
| **AI endpoint + model (+ key)** | Analytics reports and AI replies. Any OpenAI-compatible URL | your provider, e.g. `https://api.openai.com/v1` |
| **Telegram bot token** | Telegram channel | @BotFather |
| **GitHub token** | Updating from a *private* repository only | GitHub → Settings → Fine-grained token, *Contents: Read* |

Instagram goes through Zernio, so **no Meta/Facebook developer app or key is needed**. WhatsApp is linked by scanning a QR code (unofficial, Baileys: there is a ban risk; keep message volume low).

## Install

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/babak021/direct/main/install.sh)
```

The script downloads the newest **signed release** (`vX.Y.Z`), verifies its signature and SHA-256 checksum, and only then installs. It asks, in English or Persian: domain, time zone, then the optional keys (press Enter to skip). It does **not** ask for an admin: when it finishes it prints a one-time link — open it and create your **super admin** (username and password) on the first screen. The page name and logo follow the connected Instagram account automatically. Step-by-step for Ubuntu and Debian: [docs/install.md](docs/install.md).

Non-interactive (automation):

```bash
export DIRECT_ADMIN_PASSWORD='<a-strong-password>'  DIRECT_ZERNIO_KEY='…'  DIRECT_TG_TOKEN='…'
bash <(curl -fsSL https://raw.githubusercontent.com/babak021/direct/main/install.sh) \
  --lang en --domain panel.example.com --tz Europe/Berlin --admin-user admin --yes
```

Private repository: the one-liner cannot download a private script anonymously, so pass a read-only token (Contents: Read):

```bash
export GITHUB_TOKEN=github_pat_…
bash <(curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" https://raw.githubusercontent.com/babak021/direct/main/install.sh)
```

The token is used for the download and for later updates; it is never written into `.git/config`.
Run `deploy/install.sh --help` for every option (`--dir`, `--http-port`, `--https-port`, `--docker-mirror`, `--no-firewall`, `--no-updater`, `--force`).

What the installer does, in order: checks OS/RAM/disk/network → installs git, rsync, openssl and **Docker** → asks the questions → writes `.env` (random secrets, mode 600) → builds and starts 5 containers (database, web, worker, WhatsApp, Caddy HTTPS) → waits until the panel answers → checks HTTPS from outside → applies your keys (the super admin is created by you in the browser, on the one-time setup link) → opens the firewall ports in `ufw` (only if it is active) → installs the updater and the `direct-panel` command. Running it again on an installed folder only repairs/starts services; it never overwrites your data or `.env`.

Open the one-time link, create the super admin, sign in. Then **Settings → Connections**: connect Instagram, scan the WhatsApp QR, add the Telegram bot. Then run `direct-panel backup-key` once (see Backup).

## Everyday commands

```text
direct-panel status                    containers + panel address
direct-panel health                    read-only health report (containers, channels, queue, disk/RAM/CPU)
direct-panel logs [web|worker|wa|db|caddy]
direct-panel update [--check|--force|--rollback]
direct-panel backup [file]             database + media + WhatsApp session + keys -> one file
direct-panel keys                      enter or change the service keys (Zernio, AI, Telegram)
direct-panel backup-key                create the backup encryption key (private half shown once)
direct-panel restore <file>            restore (a safety copy of the current state is made first)
direct-panel uninstall [--purge]       remove the panel (see below)
```

### Update

Panel: **Settings → General → Update** (super admin only; the server checks GitHub once a day), or `direct-panel update`. Only **signed releases** of this repository are installed: the SSH signature, the SHA-256 checksum of every file and the version must all match, older versions are refused, and a release that asks for more container privileges is refused. The updater then **backs up the database (encrypted) and code**, rebuilds, restarts, checks health, and **rolls back automatically** if anything fails. `.env` and your data are never touched. Plain pushes to `main` are never installed.

Maintainers, publishing a release: bump `VERSION` (`MAJOR.MINOR.PATCH`), add a `CHANGELOG.md` entry, commit, then `bash deploy/release.sh vX.Y.Z` (signs the tag with the release key) and push both `main` and the tag. Server AI (WhatsApp/Telegram replies, analytics, studio): `DIRECT_LLM_KEY=… python manage.py configure --llm-url http://host.docker.internal:20128/v1 --llm-model Free` (any OpenAI-compatible gateway; the panel shows no model/key fields, owners only write reply instructions).

### Backup and restore

**Encrypt backups (do this once):** `direct-panel backup-key` creates a key pair, stores only the public half in `.env` and shows the **private key once**. Save it off the server (password manager or paper). From then on every backup (`direct-panel backup`, the pre-update database dump, the final uninstall backup) is AES-256-GCM encrypted (`.tgz.enc`); a stolen server or file cannot be read, and without the private key no backup can be restored. `restore` asks for the key with hidden input (or reads `DIRECT_BACKUP_KEY`). Without a key, backups are written unencrypted with a warning.

Full guide incl. a restore drill: [docs/backup.md](docs/backup.md).

`direct-panel backup` writes one private file (default folder is printed by the command). It contains your **secrets and the WhatsApp session**: store it somewhere private. `direct-panel restore FILE` replaces the database, media and WhatsApp session, keeps the file's encryption key so stored API keys stay readable, and re-registers the Zernio webhook. Move to a new server: install, then restore.

Only campaigns (not people/messages)? **Settings → General** (campaign export / import cards) moves campaigns as a JSON file between panels.

### Uninstall

```bash
direct-panel uninstall            # stops and removes containers/images; DATA IS KEPT; reinstall resumes
direct-panel uninstall --purge    # removes everything incl. database, media and the folder; saves a final backup first
```

Docker itself and your backups folder are not removed.

## Gallery

<details><summary><b>Dashboard</b></summary>

<img src="docs/screenshots/dashboard-light.webp" width="49%" alt="Dashboard light"> <img src="docs/screenshots/dashboard-dark.webp" width="49%" alt="Dashboard dark">

</details>
<details><summary><b>Campaigns</b></summary>

<img src="docs/screenshots/campaigns-light.webp" width="49%" alt="Campaigns light"> <img src="docs/screenshots/campaigns-dark.webp" width="49%" alt="Campaigns dark">

</details>
<details><summary><b>Campaign builder</b></summary>

<img src="docs/screenshots/campaign-edit-light.webp" width="49%" alt="Campaign builder light"> <img src="docs/screenshots/campaign-edit-dark.webp" width="49%" alt="Campaign builder dark">

</details>
<details><summary><b>Scheduler</b></summary>

<img src="docs/screenshots/scheduler-light.webp" width="49%" alt="Scheduler light"> <img src="docs/screenshots/scheduler-dark.webp" width="49%" alt="Scheduler dark">

</details>
<details><summary><b>Studio · video editor</b></summary>

<img src="docs/screenshots/studio-editor-light.webp" width="49%" alt="Studio · video editor light"> <img src="docs/screenshots/studio-editor-dark.webp" width="49%" alt="Studio · video editor dark">

</details>
<details><summary><b>Studio · image maker</b></summary>

<img src="docs/screenshots/studio-images-light.webp" width="49%" alt="Studio · image maker light"> <img src="docs/screenshots/studio-images-dark.webp" width="49%" alt="Studio · image maker dark">

</details>
<details><summary><b>Instagram inbox</b></summary>

<img src="docs/screenshots/inbox-light.webp" width="49%" alt="Instagram inbox light"> <img src="docs/screenshots/inbox-dark.webp" width="49%" alt="Instagram inbox dark">

</details>
<details><summary><b>WhatsApp mirror</b></summary>

<img src="docs/screenshots/whatsapp-light.webp" width="49%" alt="WhatsApp mirror light"> <img src="docs/screenshots/whatsapp-dark.webp" width="49%" alt="WhatsApp mirror dark">

</details>
<details><summary><b>Customers</b></summary>

<img src="docs/screenshots/customers-light.webp" width="49%" alt="Customers light"> <img src="docs/screenshots/customers-dark.webp" width="49%" alt="Customers dark">

</details>
<details><summary><b>Customer profile</b></summary>

<img src="docs/screenshots/customer-light.webp" width="49%" alt="Customer profile light"> <img src="docs/screenshots/customer-dark.webp" width="49%" alt="Customer profile dark">

</details>
<details><summary><b>Analytics</b></summary>

<img src="docs/screenshots/analytics-light.webp" width="49%" alt="Analytics light"> <img src="docs/screenshots/analytics-dark.webp" width="49%" alt="Analytics dark">

</details>
<details><summary><b>Post analytics</b></summary>

<img src="docs/screenshots/post-analytics-light.webp" width="49%" alt="Post analytics light"> <img src="docs/screenshots/post-analytics-dark.webp" width="49%" alt="Post analytics dark">

</details>
<details><summary><b>Connections</b></summary>

<img src="docs/screenshots/settings-light.webp" width="49%" alt="Connections light"> <img src="docs/screenshots/settings-dark.webp" width="49%" alt="Connections dark">

</details>

## Troubleshooting

- **HTTPS error / no certificate**: the domain's A record must point to this server and ports 80/443 must be open; wait a minute and reload.
- **Port already in use**: stop the other web server or use another server; a domain needs 80/443.
- **Cannot reach Docker Hub** (restricted networks): `--docker-mirror https://your-mirror`.
- **Instagram says "needs reconnect"**: Settings → Connections → Reconnect.
- **WhatsApp history is empty**: history import is off by default; set `WA_FULL_HISTORY=1` in `.env`, recreate the `wa` service, then link with a fresh QR.
- **WhatsApp stays `connecting`, log shows 428**: WhatsApp rejects this datacenter IP; route the sidecar through a residential proxy or WARP (`docker-compose.override.yml`, kept by the updater).
- More: [docs/troubleshooting.md](docs/troubleshooting.md).
- Installer log: `/var/log/direct-panel-install.log`. Service logs: `direct-panel logs`.

## Security notes

- Secrets are stored encrypted, masked in logs, and never shipped in this repository. Backups are encrypted to your own key.
- Updates install only from signed releases of this repository.
- Sign-ins and admin changes are recorded in **Settings → Admins → Security events**.
- This repository contains no keys, accounts, customer data or server addresses.

## Disclaimer

WhatsApp Web automation is unofficial and may get a number blocked. Use at your own risk and respect each platform's terms.

## License

MIT, see [LICENSE](LICENSE). Third-party components and their licences: [THIRD_PARTY.md](THIRD_PARTY.md).

---

<a id="فارسی"></a>

<div dir="rtl">

# فارسی

## این برنامه چیست؟

یک پنل روی سرور خودتان، با داده‌های خودتان. پاسخ خودکار شبیه انسان (تأخیر تایپ، استراحت، ساعت کاری)، صندوق پیام یکپارچه، سازندهٔ کمپین با جریان چندمرحله‌ای، **آینهٔ دقیق واتس‌اپ که با گوشی یکی است**، زمان‌بندی پست و ریلز و استوری، ویرایشگر ویدیو داخل مرورگر، یک CRM کوچک و آنالیز اینستاگرام. رابط فارسی راست‌به‌چپ با تم روشن و تیره.

| بخش | امکانات |
|---|---|
| کمپین‌ها | کمپین کامنت پست، استوری و دایرکت؛ کلمه کلیدی، دکمه، جریان چندمرحله‌ای، شرط فالو، پیام صوتی، تایمر |
| صندوق پیام | اینستاگرام (دایرکت / استوری / کامنت)، واتس‌اپ، تلگرام؛ پاسخ دستی ربات همان گفتگو را خاموش می‌کند |
| واتس‌اپ | آینهٔ دوطرفهٔ دقیق: تاریخچه، پیام‌های تایپ‌شده در گوشی، تیک‌ها، ویرایش و حذف |
| زمان‌بندی | پست، کاروسل، ریلز، استوری و ریلز آزمایشی با کاور و زمان دقیق |
| استودیو | ویرایشگر ویدیو که داخل مرورگر شما اجرا می‌شود (روی سرور رندر نمی‌شود) |
| مشتریان | مرحله، اطلاعات تماس، برچسب، یادداشت، تاریخ پیگیری و آمار (عمداً بدون فاکتور) |
| آنالیز | ریچ، تعامل، امتیاز سلامت، بهترین زمان‌ها و گزارش اختیاری با هوش مصنوعی |
| امنیت | محافظت ورود، رمزنگاری کلیدها، پشتیبان رمزشده، به‌روزرسانی امضاشده |
| عملیات | نصب با یک خط، به‌روزرسانی از GitHub با بازگشت خودکار، پشتیبان و بازیابی تک‌فایل |

## پیش‌نیازها

- یک سرور لینوکس: **اوبونتو ۲۲.۰۴ / ۲۴.۰۴ یا دبیان ۱۲** (آزموده‌شده)، **۱ هسته، ۲ گیگابایت رم، ۵ گیگابایت فضای آزاد**، معماری x86_64 یا arm64، کاربر root یا کاربر دارای sudo، و آزاد بودن پورت‌های **۸۰ و ۴۴۳** (۴۴۳ را می‌شود با `--https-port` عوض کرد).
- یک **دامنه** که رکورد A آن به آی‌پی سرور اشاره کند. آی‌پی خالی هم کار می‌کند ولی گواهی خودامضا می‌گیرد و وبهوک اینستاگرام و تلگرام به آن نمی‌رسد.
- بقیه‌چیز (Docker، Compose، git، rsync …) خودکار نصب می‌شود.

## کلیدهایی که ممکن است بخواهد

همه در زمان نصب اختیاری‌اند. تلگرام در **تنظیمات ← اتصال‌ها** وصل می‌شود؛ کلید زرنیو و درگاه هوش مصنوعی را صاحب سرور هنگام نصب یا بعداً با دستور `direct-panel keys` وارد می‌کند، نه در پنل. در این مخزن هیچ کلید، اکانت یا آدرسی نیست؛ مشخصات شما هنگام نصب پرسیده می‌شود و فقط روی سرور خودتان می‌ماند.

| کلید | کاربرد | از کجا |
|---|---|---|
| **کلید API زرنیو** | پیام، کامنت، انتشار و آنالیز اینستاگرام | https://zernio.com ← API keys |
| **آدرس و نام مدل هوش مصنوعی (و کلید)** | گزارش آنالیز و پاسخ هوشمند؛ هر آدرس سازگار با OpenAI | سرویس‌دهندهٔ شما، مثلاً `https://api.openai.com/v1` |
| **توکن ربات تلگرام** | کانال تلگرام | @BotFather |
| **توکن GitHub** | فقط برای به‌روزرسانی از مخزن *خصوصی* | GitHub ← Settings ← Fine-grained token با دسترسی *Contents: Read* |

اینستاگرام از طریق زرنیو وصل می‌شود، پس **به اپ یا کلید متا/فیسبوک نیازی نیست**. واتس‌اپ با اسکن QR وصل می‌شود (غیررسمی و بر پایهٔ Baileys؛ احتمال مسدود شدن شماره هست، حجم پیام را کم نگه دارید).

## نصب

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/babak021/direct/main/install.sh)
```

اسکریپت آخرین **نسخهٔ امضاشده** (`vX.Y.Z`) را دریافت می‌کند، امضا و چک‌سام SHA-256 آن را بررسی می‌کند و فقط بعد از آن نصب می‌کند. به فارسی یا انگلیسی می‌پرسد: دامنه و منطقهٔ زمانی، و بعد کلیدهای اختیاری (برای رد کردن Enter بزنید). مدیر را **نمی‌پرسد**: در پایان یک لینک یک‌بارمصرف چاپ می‌کند؛ آن را باز کنید و «سوپرادمین» (نام کاربری و رمز) را همان‌جا بسازید. نام و لوگوی صفحه خودکار از اکانت اینستاگرامِ وصل‌شده گرفته می‌شود. راهنمای قدم‌به‌قدم اوبونتو و دبیان: [docs/install.md](docs/install.md).

نصب بدون سؤال (برای اتوماسیون):

```bash
export DIRECT_ADMIN_PASSWORD='<a-strong-password>'  DIRECT_ZERNIO_KEY='…'  DIRECT_TG_TOKEN='…'
bash <(curl -fsSL https://raw.githubusercontent.com/babak021/direct/main/install.sh) \
  --lang fa --domain panel.example.com --tz Asia/Tehran --admin-user admin --yes
```

مخزن خصوصی: اسکریپت تک‌خطی بدون توکن نمی‌تواند فایل خصوصی را بگیرد؛ توکن فقط‌خواندنی (Contents: Read) بدهید:

```bash
export GITHUB_TOKEN=github_pat_…
bash <(curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" https://raw.githubusercontent.com/babak021/direct/main/install.sh)
```

توکن برای دانلود و به‌روزرسانی‌های بعدی استفاده می‌شود و در `.git/config` نوشته نمی‌شود.
همهٔ گزینه‌ها: `deploy/install.sh --help` (`--dir`، `--http-port`، `--https-port`، `--docker-mirror`، `--no-firewall`، `--no-updater`، `--force`).

مراحل نصب‌کننده به ترتیب: بررسی سیستم‌عامل، رم، دیسک و اینترنت ← نصب git و rsync و openssl و **Docker** ← پرسیدن سؤال‌ها ← نوشتن `.env` (کلیدهای تصادفی، دسترسی ۶۰۰) ← ساخت و اجرای ۵ کانتینر (دیتابیس، وب، ورکر، واتس‌اپ، Caddy برای HTTPS) ← صبر تا پنل پاسخ بدهد ← بررسی HTTPS از بیرون ← اعمال کلیدها (سوپرادمین را شما در مرورگر و با لینک راه‌اندازی می‌سازید) ← باز کردن پورت‌ها در `ufw` (فقط اگر فعال باشد) ← نصب به‌روزرسانگر و دستور `direct-panel`. اجرای دوباره روی پوشهٔ نصب‌شده فقط سرویس‌ها را ترمیم و اجرا می‌کند و داده یا `.env` را بازنویسی نمی‌کند.

لینک یک‌بارمصرف را باز کنید، سوپرادمین را بسازید و وارد شوید. بعد **تنظیمات ← اتصال‌ها**: اینستاگرام را وصل کنید، QR واتس‌اپ را اسکن کنید و ربات تلگرام را اضافه کنید. سپس یک‌بار `direct-panel backup-key` را اجرا کنید (بخش پشتیبان).

## دستورهای روزمره

```text
direct-panel status                    وضعیت کانتینرها و آدرس پنل
direct-panel health                    گزارش سلامت فقط‌خواندنی (سرویس‌ها، کانال‌ها، صف، دیسک/رم/پردازنده)
direct-panel logs [web|worker|wa|db|caddy]
direct-panel update [--check|--force|--rollback]
direct-panel backup [file]             دیتابیس + رسانه + نشست واتس‌اپ + کلیدها ← یک فایل
direct-panel keys                      وارد کردن یا تغییر کلیدها (زرنیو، هوش مصنوعی، تلگرام)
direct-panel backup-key                ساخت کلید رمزنگاری پشتیبان (کلید خصوصی یک‌بار نمایش داده می‌شود)
direct-panel restore <file>            بازیابی (ابتدا از وضعیت فعلی یک نسخهٔ ایمنی گرفته می‌شود)
direct-panel uninstall [--purge]       حذف پنل (پایین‌تر توضیح داده شده)
```

### به‌روزرسانی

از پنل: **تنظیمات ← عمومی ← به‌روزرسانی** (فقط سوپرادمین؛ سرور روزی یک‌بار GitHub را بررسی می‌کند)، یا `direct-panel update`. فقط **نسخه‌های امضاشدهٔ** همین مخزن نصب می‌شوند: امضای SSH، چک‌سام SHA-256 همهٔ فایل‌ها و شمارهٔ نسخه باید یکی باشند، نسخهٔ قدیمی‌تر رد می‌شود و نسخه‌ای که دسترسی بیشتری برای کانتینرها بخواهد هم رد می‌شود. سپس **از دیتابیس (رمزشده) و کد پشتیبان گرفته می‌شود**، ساخت و راه‌اندازی مجدد انجام می‌شود، سلامت بررسی می‌شود و اگر چیزی خراب شود **خودکار به نسخهٔ قبل برمی‌گردد**. به `.env` و داده‌ها دست نمی‌زند. push معمولی به `main` هرگز نصب نمی‌شود.

برای نگه‌دارنده، انتشار نسخه: `VERSION` را بالا ببرید (`MAJOR.MINOR.PATCH`)، در `CHANGELOG.md` بنویسید، commit کنید، سپس `bash deploy/release.sh vX.Y.Z` (امضا با کلید انتشار) و هم `main` و هم tag را push کنید. هوش مصنوعی سرور (پاسخ واتس‌اپ/تلگرام، آنالیز، استودیو): `DIRECT_LLM_KEY=… python manage.py configure --llm-url http://host.docker.internal:20128/v1 --llm-model Free`؛ در پنل فیلد مدل و کلید نیست و مالک فقط دستورالعمل پاسخ را می‌نویسد.

### پشتیبان و بازیابی

**رمزنگاری پشتیبان (یک‌بار انجام دهید):** `direct-panel backup-key` یک جفت کلید می‌سازد؛ فقط نیمهٔ عمومی در `.env` ذخیره می‌شود و **کلید خصوصی فقط یک‌بار** نمایش داده می‌شود. آن را بیرون از سرور نگه دارید (مدیر رمز یا کاغذ). از آن به بعد همهٔ پشتیبان‌ها (`direct-panel backup`، پشتیبان دیتابیس قبل از به‌روزرسانی، پشتیبان نهایی حذف) با AES-256-GCM رمز می‌شوند (`.tgz.enc`)؛ سرور یا فایل دزدیده‌شده خوانا نیست و بدون کلید خصوصی هیچ پشتیبانی بازیابی نمی‌شود. `restore` کلید را پنهان می‌پرسد (یا از `DIRECT_BACKUP_KEY` می‌خواند). بدون کلید، پشتیبان رمزنشده و با هشدار ساخته می‌شود.

راهنمای کامل همراه با تمرین بازیابی: [docs/backup.md](docs/backup.md).

`direct-panel backup` یک فایل خصوصی می‌سازد (پوشهٔ پیش‌فرض را خود دستور نشان می‌دهد). این فایل **کلیدها و نشست واتس‌اپ** را دارد؛ جای خصوصی نگه دارید. `direct-panel restore FILE` دیتابیس، رسانه و نشست واتس‌اپ را جایگزین می‌کند، کلید رمزنگاری همان فایل را نگه می‌دارد تا کلیدهای ذخیره‌شده خوانا بمانند و وبهوک زرنیو را دوباره ثبت می‌کند. انتقال به سرور جدید: نصب، سپس بازیابی.

فقط کمپین‌ها (نه افراد و پیام‌ها)؟ **تنظیمات ← عمومی** (کارت‌های ورود و خروجی کمپین‌ها): انتقال کمپین‌ها با فایل JSON بین پنل‌ها.

### حذف

```bash
direct-panel uninstall            # کانتینرها و ایمیج‌ها حذف می‌شود؛ داده‌ها می‌ماند؛ نصب دوباره ادامه می‌دهد
direct-panel uninstall --purge    # همه‌چیز را پاک می‌کند (دیتابیس، رسانه، پوشه)؛ اول یک پشتیبان نهایی می‌گیرد
```

خود Docker و پوشهٔ پشتیبان‌های شما حذف نمی‌شوند.

## گالری

<details><summary><b>داشبورد</b></summary>

<img src="docs/screenshots/dashboard-light.webp" width="49%" alt="Dashboard light"> <img src="docs/screenshots/dashboard-dark.webp" width="49%" alt="Dashboard dark">

</details>
<details><summary><b>کمپین‌ها</b></summary>

<img src="docs/screenshots/campaigns-light.webp" width="49%" alt="Campaigns light"> <img src="docs/screenshots/campaigns-dark.webp" width="49%" alt="Campaigns dark">

</details>
<details><summary><b>سازندهٔ کمپین</b></summary>

<img src="docs/screenshots/campaign-edit-light.webp" width="49%" alt="Campaign builder light"> <img src="docs/screenshots/campaign-edit-dark.webp" width="49%" alt="Campaign builder dark">

</details>
<details><summary><b>زمان‌بندی</b></summary>

<img src="docs/screenshots/scheduler-light.webp" width="49%" alt="Scheduler light"> <img src="docs/screenshots/scheduler-dark.webp" width="49%" alt="Scheduler dark">

</details>
<details><summary><b>استودیو · ادیتور ویدیو</b></summary>

<img src="docs/screenshots/studio-editor-light.webp" width="49%" alt="Studio · video editor light"> <img src="docs/screenshots/studio-editor-dark.webp" width="49%" alt="Studio · video editor dark">

</details>
<details><summary><b>استودیو · عکس‌ساز</b></summary>

<img src="docs/screenshots/studio-images-light.webp" width="49%" alt="Studio · image maker light"> <img src="docs/screenshots/studio-images-dark.webp" width="49%" alt="Studio · image maker dark">

</details>
<details><summary><b>صندوق پیام اینستاگرام</b></summary>

<img src="docs/screenshots/inbox-light.webp" width="49%" alt="Instagram inbox light"> <img src="docs/screenshots/inbox-dark.webp" width="49%" alt="Instagram inbox dark">

</details>
<details><summary><b>آینهٔ واتس‌اپ</b></summary>

<img src="docs/screenshots/whatsapp-light.webp" width="49%" alt="WhatsApp mirror light"> <img src="docs/screenshots/whatsapp-dark.webp" width="49%" alt="WhatsApp mirror dark">

</details>
<details><summary><b>مشتریان</b></summary>

<img src="docs/screenshots/customers-light.webp" width="49%" alt="Customers light"> <img src="docs/screenshots/customers-dark.webp" width="49%" alt="Customers dark">

</details>
<details><summary><b>پروندهٔ مشتری</b></summary>

<img src="docs/screenshots/customer-light.webp" width="49%" alt="Customer profile light"> <img src="docs/screenshots/customer-dark.webp" width="49%" alt="Customer profile dark">

</details>
<details><summary><b>آنالیز</b></summary>

<img src="docs/screenshots/analytics-light.webp" width="49%" alt="Analytics light"> <img src="docs/screenshots/analytics-dark.webp" width="49%" alt="Analytics dark">

</details>
<details><summary><b>آنالیز پست</b></summary>

<img src="docs/screenshots/post-analytics-light.webp" width="49%" alt="Post analytics light"> <img src="docs/screenshots/post-analytics-dark.webp" width="49%" alt="Post analytics dark">

</details>
<details><summary><b>اتصال‌ها</b></summary>

<img src="docs/screenshots/settings-light.webp" width="49%" alt="Connections light"> <img src="docs/screenshots/settings-dark.webp" width="49%" alt="Connections dark">

</details>

## عیب‌یابی

- **خطای HTTPS یا نبود گواهی**: رکورد A دامنه باید به همین سرور اشاره کند و پورت‌های ۸۰ و ۴۴۳ باز باشند؛ یک دقیقه صبر و رفرش.
- **پورت اشغال است**: برنامهٔ وب دیگر را متوقف کنید یا سرور دیگری بگیرید؛ دامنه به ۸۰ و ۴۴۳ نیاز دارد.
- **دسترسی به Docker Hub نیست**: `--docker-mirror https://your-mirror`.
- **اینستاگرام «نیاز به اتصال مجدد» می‌گوید**: تنظیمات ← اتصال‌ها ← اتصال مجدد.
- **تاریخچهٔ واتس‌اپ خالی است**: ورود تاریخچه به‌طور پیش‌فرض خاموش است؛ `WA_FULL_HISTORY=1` را در `.env` بگذارید، سرویس `wa` را دوباره بسازید و با QR تازه وصل شوید.
- **واتس‌اپ روی `connecting` می‌ماند و در لاگ 428 هست**: واتس‌اپ آی‌پی دیتاسنتر را رد می‌کند؛ سرویس واتس‌اپ را از پروکسی خانگی یا WARP عبور دهید (`docker-compose.override.yml`؛ به‌روزرسان آن را دست نمی‌زند).
- موارد بیشتر: [docs/troubleshooting.md](docs/troubleshooting.md).
- لاگ نصب: `/var/log/direct-panel-install.log` و لاگ سرویس‌ها: `direct-panel logs`.

## نکات امنیتی

- کلیدها رمزنگاری‌شده نگه‌داری می‌شوند، در لاگ‌ها پوشانده می‌شوند و هرگز در این مخزن نیستند. پشتیبان‌ها با کلید خود شما رمز می‌شوند.
- به‌روزرسانی فقط از نسخه‌های امضاشدهٔ همین مخزن نصب می‌شود.
- ورودها و تغییر ادمین‌ها در **تنظیمات ← ادمین‌ها ← رویدادهای امنیتی** ثبت می‌شود.
- این مخزن کلید، حساب، داده مشتری یا آدرس سرور شخصی ندارد.

## سلب مسئولیت

اتوماسیون واتس‌اپ وب غیررسمی است و ممکن است شماره مسدود شود. با مسئولیت خودتان استفاده کنید و قوانین هر پلتفرم را رعایت کنید.

## مجوز

MIT، فایل [LICENSE](LICENSE). نرم‌افزارهای جانبی و مجوزشان: [THIRD_PARTY.md](THIRD_PARTY.md).

</div>
