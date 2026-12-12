# Backup and restore · پشتیبان و بازیابی

[English](#english) · [فارسی](#فارسی)

<a id="english"></a>

## English

### What a backup contains
One file with the **database**, **media** (post files, campaign voices), the **WhatsApp session** and `.env` (all keys).
Anyone holding an unencrypted backup can read everything, so encrypt it.

### 1. Turn on encryption (once per server)
```bash
direct-panel backup-key
```
This creates a key pair. Only the **public** half is written to `.env` (`BACKUP_PUBKEY`). The **private key** (`DPK1-…`)
is printed **once** on your terminal and is never stored on the server. Put it in a password manager or on paper.
From now on every backup is AES-256-GCM encrypted (X25519 key agreement, authenticated 1 MiB chunks). A stolen server or
backup file cannot be decrypted, and a changed, truncated or reordered file is rejected on restore.
**Lose the private key = lose every backup.** Running `backup-key` again creates a new pair; older backups still need the old key.

### 2. Make a backup
```bash
direct-panel backup                        # -> /root/direct-panel-backups/direct-YYYYmmdd-HHMMSS.tgz.enc (mode 600)
direct-panel backup /mnt/usb/panel.tgz.enc # any path
```
Automatic backups also happen: before every update (database only, encrypted, last 5 kept in `.update/backups/`),
before every restore (a safety copy) and before `uninstall --purge` (a final backup).
Copy backups **off the server** (`scp`, object storage): a backup on the same disk does not survive a lost server.

### 3. Restore
```bash
direct-panel restore /root/direct-panel-backups/direct-20261212-133000.tgz.enc
```
It asks for the private key with hidden input (or reads `DIRECT_BACKUP_KEY` from the environment; never pass it as an argument),
makes a safety copy of the current state, replaces database, media and WhatsApp session, keeps the backup's encryption key for
stored secrets, restarts the services and re-registers the Zernio webhook. Add `--yes` to skip the confirmation.

**Move to a new server:** install there (same or new domain), copy the backup over, `direct-panel restore FILE`.
If the address changed, reconnect the Telegram bot in Settings.

### 4. Test your backups
A backup you never restored is a guess. Once after setup, and after big changes, run a drill on a spare server or a
second install folder (`--dir /root/drill --http-port 18080 --https-port 18443 --no-updater`): restore the newest backup,
sign in, check campaigns and a WhatsApp chat, then `direct-panel uninstall --purge --yes` in that folder.

### Campaigns only
**Settings → General** (campaign import / export cards) exports/imports campaigns as JSON between panels. Imported campaigns arrive switched off.

### Retention
`RETENTION_DAYS=N` in `.env` deletes message texts and finished send records older than N days (0 = keep everything).
Contacts, campaigns and CRM notes are kept. Published post files are deleted 24 hours after the post time.

---

<a id="فارسی"></a>

<div dir="rtl">

## فارسی

### پشتیبان شامل چیست؟
یک فایل شامل **دیتابیس**، **رسانه‌ها** (فایل پست‌ها، ویس کمپین‌ها)، **نشست واتس‌اپ** و `.env` (همهٔ کلیدها).
هر کسی پشتیبانِ رمزنشده را داشته باشد همه‌چیز را می‌خواند؛ پس آن را رمز کنید.

### ۱. فعال کردن رمزنگاری (یک‌بار برای هر سرور)
دستور `direct-panel backup-key` یک جفت کلید می‌سازد. فقط نیمهٔ **عمومی** در `.env` (`BACKUP_PUBKEY`) نوشته می‌شود. **کلید خصوصی** (`DPK1-…`) فقط **یک‌بار** روی ترمینال نمایش داده می‌شود و روی سرور ذخیره نمی‌شود؛ آن را در مدیر رمز یا روی کاغذ نگه دارید.
از آن به بعد هر پشتیبان با AES-256-GCM رمز می‌شود. سرور یا فایل دزدیده‌شده قابل رمزگشایی نیست و فایلِ تغییرکرده، ناقص یا جابه‌جاشده هنگام بازیابی رد می‌شود.
**کلید خصوصی گم شود = همهٔ پشتیبان‌ها از دست رفته‌اند.** اجرای دوبارهٔ `backup-key` جفت جدید می‌سازد و پشتیبان‌های قدیمی همچنان کلید قدیمی را لازم دارند.

### ۲. گرفتن پشتیبان
`direct-panel backup` فایل را در `/root/direct-panel-backups/` (دسترسی ۶۰۰) می‌سازد؛ مسیر دلخواه هم می‌شود داد.
پشتیبان خودکار هم گرفته می‌شود: قبل از هر به‌روزرسانی (فقط دیتابیس، رمزشده، ۵ تای آخر)، قبل از هر بازیابی (نسخهٔ ایمنی) و قبل از `uninstall --purge` (پشتیبان نهایی).
پشتیبان‌ها را **بیرون از سرور** هم نگه دارید؛ پشتیبانی که روی همان دیسک است با از دست رفتن سرور از بین می‌رود.

### ۳. بازیابی
`direct-panel restore FILE` کلید خصوصی را پنهان می‌پرسد (یا از `DIRECT_BACKUP_KEY` در محیط می‌خواند؛ هرگز آن را به‌صورت آرگومان ندهید)، از وضعیت فعلی نسخهٔ ایمنی می‌گیرد، دیتابیس و رسانه و نشست واتس‌اپ را جایگزین می‌کند، کلید رمزنگاری پشتیبان را برای کلیدهای ذخیره‌شده نگه می‌دارد، سرویس‌ها را راه‌اندازی می‌کند و وبهوک زرنیو را دوباره ثبت می‌کند. با `--yes` تأیید پرسیده نمی‌شود.

**انتقال به سرور جدید:** آنجا نصب کنید، فایل پشتیبان را منتقل کنید و `direct-panel restore FILE` بزنید. اگر آدرس عوض شده، ربات تلگرام را در تنظیمات دوباره وصل کنید.

### ۴. آزمایش پشتیبان
پشتیبانی که هرگز بازیابی نشده فقط یک حدس است. یک‌بار بعد از راه‌اندازی و بعد از تغییرهای بزرگ، روی سرور یدک یا یک پوشهٔ نصب دوم (`--dir /root/drill --http-port 18080 --https-port 18443 --no-updater`) جدیدترین پشتیبان را بازیابی کنید، وارد شوید، کمپین‌ها و یک گفتگوی واتس‌اپ را ببینید و بعد در همان پوشه `direct-panel uninstall --purge --yes` بزنید.

### فقط کمپین‌ها
**تنظیمات ← عمومی** (کارت‌های ورود و خروجی کمپین‌ها): خروجی و ورودی JSON کمپین‌ها بین پنل‌ها. کمپین‌های واردشده خاموش وارد می‌شوند.

### نگه‌داری داده
`RETENTION_DAYS=N` در `.env` متن پیام‌ها و سوابق ارسالِ تمام‌شدهٔ قدیمی‌تر از N روز را پاک می‌کند (۰ = نگه‌داشتن همه). مخاطب‌ها، کمپین‌ها و یادداشت‌های CRM می‌مانند. فایل پست‌های منتشرشده ۲۴ ساعت بعد از زمان انتشار پاک می‌شوند.

</div>
