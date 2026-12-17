# Troubleshooting · عیب‌یابی

[English](#english) · [فارسی](#فارسی)

<a id="english"></a>

## English

Start with the read-only report; it changes nothing and prints no secrets:
```bash
direct-panel health          # containers, login page, channels, queue, failed jobs, log errors, disk/RAM/CPU
direct-panel logs web        # or worker | wa | db | caddy
```
Installer log: `/var/log/direct-panel-install.log`. A monitoring tool can poll `https://your-domain/healthz` (200 = ok, 503 = problem).

| Symptom | Cause | Fix |
|---|---|---|
| Browser: certificate error / site unreachable | DNS not pointing to the server, or port 80/443 closed | fix the A record, open 80 and 443 (cloud firewall too), wait a minute; `direct-panel logs caddy` shows ACME errors |
| Installer: "port is already used" | another web server or a VPN on 80/443 | stop it, or use `--https-port 8443` (a domain still needs 80) |
| Installer: cannot reach Docker Hub / PyPI / npm | restricted network | `--docker-mirror https://your-mirror`, or check DNS and outbound HTTPS |
| `/setup/` says locked | the link was opened without its token, or a super admin already exists | use the full link printed at the end of the install. Lost it: run the installer again on the same folder (it repairs without touching data) |
| "Too many failed attempts" on login | repeated wrong passwords | wait a while and try again; the owner can review **Settings → Admins → Security events** |
| Instagram account shows "needs reconnection" | the Instagram session expired | owner: Settings → Connections → Reconnect |
| Instagram messages not arriving | webhook not registered or no trusted HTTPS | see [zernio.md](zernio.md) |
| WhatsApp stays `connecting`, log shows `428` | WhatsApp rejects this datacenter IP (not a code problem) | route the sidecar through a residential proxy or Cloudflare WARP in `docker-compose.override.yml` (the updater never touches it), or use another host |
| WhatsApp shows a QR forever | never linked | scan it on the phone: WhatsApp → Linked devices |
| WhatsApp old chats missing | history import is off by default | `WA_FULL_HISTORY=1` in `.env`, `docker compose up -d wa`, link with a fresh QR |
| Telegram bot silent | Telegram needs a public HTTPS URL on 443, 80, 88 or 8443 | use a domain with a trusted certificate on one of those ports, reconnect the bot |
| Bot not answering but nothing failed | designed delays: reply delay, typing time, rest after N replies, work hours, paused, human took over | check Settings → behaviour and the queue; this is normal behaviour |
| Update failed | the updater rolled back automatically | the reason is in the update log on the settings page; `direct-panel update --check` |
| Bell: disk / RAM / CPU warning | the server is short of resources | delete old backups, add swap or RAM; `direct-panel health` shows the numbers |
| A container is `unhealthy` | crash loop or out of memory | `direct-panel logs <service>`; `docker compose up -d <service>` |

Still stuck? Open an issue with the output of `direct-panel health` (it contains no secrets). Never post `.env` or a backup file.

---

<a id="فارسی"></a>

<div dir="rtl">

## فارسی

اول گزارش فقط‌خواندنی را بگیرید؛ چیزی را تغییر نمی‌دهد و کلیدی چاپ نمی‌کند: `direct-panel health` (کانتینرها، صفحهٔ ورود، کانال‌ها، صف، کارهای ناموفق، خطاهای لاگ، دیسک/رم/پردازنده) و `direct-panel logs web` (یا worker، wa، db، caddy).
لاگ نصب: `/var/log/direct-panel-install.log`. ابزار مانیتورینگ می‌تواند `https://your-domain/healthz` را بررسی کند (۲۰۰ = سالم، ۵۰۳ = مشکل).

- **خطای گواهی یا باز نشدن سایت**: DNS به سرور اشاره نمی‌کند یا پورت ۸۰/۴۴۳ بسته است. رکورد A را درست کنید، ۸۰ و ۴۴۳ را باز کنید (فایروال سرویس ابری هم)، یک دقیقه صبر کنید؛ `direct-panel logs caddy` خطای ACME را نشان می‌دهد.
- **«پورت اشغال است» در نصب**: وب‌سرور دیگر یا VPN روی ۸۰/۴۴۳. آن را متوقف کنید یا `--https-port 8443` بدهید (دامنه همچنان ۸۰ را لازم دارد).
- **دسترسی به Docker Hub / PyPI / npm نیست**: شبکهٔ محدود؛ `--docker-mirror https://your-mirror` یا بررسی DNS و HTTPS خروجی.
- **صفحهٔ `/setup/` قفل است**: لینک بدون توکن باز شده یا سوپرادمین از قبل ساخته شده. لینک کاملی را که آخر نصب چاپ شد باز کنید. اگر گم شد: نصب‌کننده را دوباره روی همان پوشه اجرا کنید (بدون دست‌زدن به داده‌ها ترمیم می‌کند).
- **«تعداد تلاش‌های ناموفق زیاد است»**: رمز اشتباه پشت‌سرهم؛ کمی صبر کنید و دوباره امتحان کنید. جزئیات در **تنظیمات ← ادمین‌ها ← رویدادهای امنیتی**.
- **اکانت اینستاگرام «نیاز به اتصال مجدد» دارد**: نشست اینستاگرام منقضی شده؛ صاحب پنل: تنظیمات ← اتصال‌ها ← اتصال مجدد.
- **پیام‌های اینستاگرام نمی‌رسد**: وبهوک ثبت نشده یا HTTPS معتبر نیست؛ [zernio.md](zernio.md).
- **واتس‌اپ روی `connecting` می‌ماند و در لاگ `428` هست**: واتس‌اپ آی‌پی دیتاسنتر را رد می‌کند (مشکل کد نیست). سرویس واتس‌اپ را از پروکسی خانگی یا Cloudflare WARP در `docker-compose.override.yml` عبور دهید (به‌روزرسان به آن دست نمی‌زند) یا سرور دیگری بگیرید.
- **واتس‌اپ مدام QR نشان می‌دهد**: هنوز وصل نشده؛ با گوشی اسکن کنید: واتس‌اپ ← دستگاه‌های متصل.
- **چت‌های قدیمی واتس‌اپ نیست**: ورود تاریخچه پیش‌فرض خاموش است؛ `WA_FULL_HISTORY=1` در `.env`، سپس `docker compose up -d wa` و اتصال با QR تازه.
- **ربات تلگرام ساکت است**: تلگرام آدرس HTTPS عمومی روی پورت ۴۴۳، ۸۰، ۸۸ یا ۸۴۴۳ می‌خواهد؛ دامنه با گواهی معتبر روی یکی از این پورت‌ها و اتصال دوبارهٔ ربات.
- **ربات جواب نمی‌دهد ولی خطایی هم نیست**: تأخیرهای طراحی‌شده (تأخیر پاسخ، زمان تایپ، استراحت بعد از N پاسخ، ساعت کاری، توقف، دخالت انسان)؛ تنظیمات رفتار و صف را ببینید. این رفتار عادی است.
- **به‌روزرسانی ناموفق بود**: به‌روزرسان خودکار برگشته است؛ دلیل در لاگ به‌روزرسانی صفحهٔ تنظیمات هست؛ `direct-panel update --check`.
- **هشدار زنگوله: دیسک / رم / پردازنده**: منابع سرور کم است؛ پشتیبان‌های قدیمی را پاک کنید یا swap/رم اضافه کنید؛ `direct-panel health` عددها را نشان می‌دهد.
- **یک کانتینر `unhealthy` است**: خرابی پیاپی یا کمبود حافظه؛ `direct-panel logs <سرویس>` و `docker compose up -d <سرویس>`.

هنوز حل نشده؟ یک issue با خروجی `direct-panel health` باز کنید (کلیدی در آن نیست). هرگز `.env` یا فایل پشتیبان را منتشر نکنید.

</div>
