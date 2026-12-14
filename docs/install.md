# Installation guide · راهنمای نصب

[English](#english) · [فارسی](#فارسی)

<a id="english"></a>

## English

### 1. Server
- **Ubuntu 22.04 / 24.04** or **Debian 12** (both tested), x86_64 or arm64.
- At least **1 vCPU, 2 GB RAM, 5 GB free disk**. On 2 GB without swap, add swap first:
  ```bash
  sudo dd if=/dev/zero of=/swapfile bs=1M count=2048 && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile && echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  ```
- Ports **80** and **443** free. If 443 is taken (e.g. by a VPN), keep 80 for the certificate and use `--https-port 8443`.

### 2. Domain
Create an **A record** `panel.example.com → <server IP>` and wait until `getent hosts panel.example.com` shows the IP.
Without a domain (bare IP) the panel works with a self-signed certificate, but Instagram/Zernio webhooks and Telegram cannot reach it.

### 3. Install
As **root**, or as a user with `sudo` (the script re-runs itself with sudo and keeps your options):
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/babak021/testagram/main/install.sh) --lang en
```
Ubuntu and Debian minimal images may lack `curl`: `apt-get update && apt-get install -y curl` first.

The bootstrap downloads the newest signed release into `/opt/direct-panel` (change with `--dir`), checks its SSH signature
and SHA-256 checksum, then runs the installer. The installer:
1. checks OS, CPU architecture, RAM, disk and internet access (GitHub, PyPI, npm, Docker Hub);
2. installs git, curl, rsync, openssl and Docker (or uses `--docker-mirror` on restricted networks);
3. asks the domain and time zone (default: the server's zone), then the optional keys;
4. writes `.env` with random secrets (root, mode 600);
5. builds and starts 5 containers, waits for the panel, then checks HTTPS from outside;
6. opens the ports in `ufw` if it is active, installs the updater (systemd) and the `direct-panel` command;
7. prints a **one-time setup link**. Open it and create the super admin.

Useful options: `--domain`, `--tz Europe/Berlin`, `--http-port`, `--https-port`, `--no-firewall`, `--no-updater`, `--yes`
(no questions), `--admin-user admin` with `DIRECT_ADMIN_PASSWORD` in the environment (unattended). `deploy/install.sh --help` lists all.

### 4. After install
1. Open the setup link, create the super admin (username + password).
2. **Settings → Connections**: Instagram (see [zernio.md](zernio.md)), WhatsApp QR, Telegram bot token.
3. `direct-panel backup-key` once, save the private key off the server ([backup.md](backup.md)).
4. `direct-panel health` should show every container up and no problems.
5. Studio AI images/videos are made by this server's **Hermes** agent with its own models: give Hermes the skill
   [`hermes/direct-panel-studio/SKILL.md`](../hermes/direct-panel-studio/SKILL.md). The panel never calls Hermes and stores no key for it;
   the tabs turn on by themselves once Hermes reports what it can make.

Running the installer again on the same folder never overwrites `.env` or data: an unfinished install resumes, a finished one is repaired.

---

<a id="فارسی"></a>

<div dir="rtl">

## فارسی

### ۱. سرور
- **اوبونتو ۲۲.۰۴ / ۲۴.۰۴** یا **دبیان ۱۲** (هر دو آزموده‌شده)، معماری x86_64 یا arm64.
- حداقل **۱ هسته، ۲ گیگابایت رم، ۵ گیگابایت فضای آزاد**. روی ۲ گیگابایت بدون swap، اول swap بسازید (دستورهای بخش انگلیسی بالا).
- پورت‌های **۸۰** و **۴۴۳** آزاد باشند. اگر ۴۴۳ را برنامهٔ دیگری (مثلاً VPN) گرفته، ۸۰ را برای گواهی نگه دارید و `--https-port 8443` بدهید.

### ۲. دامنه
یک **رکورد A** بسازید: `panel.example.com ← آی‌پی سرور` و صبر کنید تا `getent hosts panel.example.com` آی‌پی را نشان دهد.
بدون دامنه (فقط آی‌پی) پنل با گواهی خودامضا کار می‌کند ولی وبهوک اینستاگرام/زرنیو و تلگرام به آن نمی‌رسد.

### ۳. نصب
با **root** یا کاربری که `sudo` دارد (اسکریپت خودش با sudo دوباره اجرا می‌شود و گزینه‌ها را نگه می‌دارد):

<div dir="ltr">

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/babak021/testagram/main/install.sh) --lang fa
```

</div>

اگر روی اوبونتو یا دبیانِ مینیمال `curl` نیست: اول `apt-get update && apt-get install -y curl`.

اسکریپت آخرین نسخهٔ امضاشده را در `/opt/direct-panel` (با `--dir` قابل تغییر) دریافت می‌کند، امضای SSH و چک‌سام SHA-256 را بررسی می‌کند و بعد نصب‌کننده را اجرا می‌کند. نصب‌کننده:
۱. سیستم‌عامل، معماری، رم، دیسک و دسترسی اینترنت (GitHub، PyPI، npm، Docker Hub) را بررسی می‌کند؛
۲. git، curl، rsync، openssl و Docker را نصب می‌کند (در شبکهٔ محدود با `--docker-mirror`)؛
۳. دامنه و منطقهٔ زمانی (پیش‌فرض: منطقهٔ خود سرور) و بعد کلیدهای اختیاری را می‌پرسد؛
۴. فایل `.env` را با کلیدهای تصادفی می‌سازد (root، دسترسی ۶۰۰)؛
۵. ۵ کانتینر را می‌سازد و اجرا می‌کند، صبر می‌کند پنل بالا بیاید و HTTPS را از بیرون بررسی می‌کند؛
۶. اگر `ufw` فعال باشد پورت‌ها را باز می‌کند و به‌روزرسان (systemd) و دستور `direct-panel` را نصب می‌کند؛
۷. یک **لینک راه‌اندازی یک‌بارمصرف** چاپ می‌کند؛ آن را باز کنید و سوپرادمین را بسازید.

گزینه‌های کاربردی: `--domain`، `--tz Asia/Tehran`، `--http-port`، `--https-port`، `--no-firewall`، `--no-updater`، `--yes` (بدون سؤال)، `--admin-user admin` همراه با `DIRECT_ADMIN_PASSWORD` در محیط (نصب خودکار). فهرست کامل: `deploy/install.sh --help`.

### ۴. بعد از نصب
۱. لینک راه‌اندازی را باز کنید و سوپرادمین (نام کاربری + رمز) را بسازید.
۲. **تنظیمات ← اتصال‌ها**: اینستاگرام ([zernio.md](zernio.md))، QR واتس‌اپ، توکن ربات تلگرام.
۳. یک‌بار `direct-panel backup-key` و نگه‌داری کلید خصوصی بیرون از سرور ([backup.md](backup.md)).
۴. `direct-panel health` باید همهٔ کانتینرها را بالا و بدون مشکل نشان دهد.
۵. عکس و ویدیوی هوش مصنوعی استودیو را **هرمس** همین سرور با مدل‌های خودش می‌سازد: مهارت
   [`hermes/direct-panel-studio/SKILL.md`](../hermes/direct-panel-studio/SKILL.md) را به هرمس بدهید. پنل هیچ‌وقت هرمس را صدا نمی‌زند و کلیدی از آن نگه نمی‌دارد؛
   وقتی هرمس اعلام کند چه چیزی می‌تواند بسازد، تب‌ها خودکار فعال می‌شوند.

اجرای دوبارهٔ نصب‌کننده روی همان پوشه هرگز `.env` یا داده را بازنویسی نمی‌کند: نصب نیمه‌کاره ادامه می‌یابد و نصب کامل فقط ترمیم می‌شود.

</div>
