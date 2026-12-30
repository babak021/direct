# Zernio integration · اتصال زرنیو

[English](#english) · [فارسی](#فارسی)

<a id="english"></a>

## English

Instagram is reached through [Zernio](https://zernio.com), a paid API. No Meta/Facebook developer app is needed.
End users of the panel never see the word "Zernio": they only see **Connect Instagram**.

### What Zernio is used for
Direct messages and private replies, comment replies, publishing posts/reels/stories/trial reels, account and post lists,
analytics, and the webhook that delivers new messages and comments in real time.

### Owner setup (on the server, once)
1. Create an API key in the Zernio dashboard.
2. Run `direct-panel keys` and paste it (hidden input). For scripts, put it in **without it appearing in shell history or `ps`**: save it to a root-only file, then
   ```bash
   cd /opt/direct-panel
   DIRECT_ZERNIO_KEY="$(tr -d '\r\n ' </root/zernio-key.txt)" \
     docker compose exec -T -e DIRECT_ZERNIO_KEY web python manage.py configure --webhook
   shred -u /root/zernio-key.txt
   ```
   The key is stored encrypted in the database. `--webhook` registers `PUBLIC_URL/hooks/zernio/` with a random signing secret;
   every incoming webhook is checked with HMAC and duplicates are dropped.
3. The panel needs a **domain with a trusted HTTPS certificate**, otherwise Zernio cannot deliver webhooks.

### Connecting an account (in the panel)
**Settings → Connections → Connect Instagram** opens Instagram's own login in a new tab. Instagram's consent screen names the
Zernio app (this cannot be hidden). After approval the tab closes and the account appears; up to 2 Instagram accounts.

### Limits that matter (from docs.zernio.com)
| Limit | Value | What the panel does |
|---|---|---|
| Outbound DMs + private replies | 10,000 / month per Zernio team | daily ceiling of 330 shared by all Instagram accounts; public comment replies do not count |
| API rate limit | `429` + `Retry-After` | the whole panel pauses Zernio calls for that time (5 s to 1 h), queued work waits |
| Button DM | 640 chars, button title 20 chars | enforced in the campaign builder |
| Private reply to a non-follower | plain text only, one per comment | the bot never sends buttons there |
| Media | image 8 MB; video 300 MB (reel/carousel), 100 MB (story); reel 15 min, carousel 90 s, story 60 s | checked in the browser and again on the server |
| Editing a published post | not possible on Instagram | only scheduled (unpublished) posts can be edited |

Publishing is protected against duplicates (form nonce + Zernio idempotency key per post).

### Troubleshooting
- **"needs reconnection"** on an account: the Instagram session expired; the owner clicks *Reconnect* in Settings.
- **Webhooks not arriving**: check the domain certificate (`curl -I https://your-domain/login/`), then re-run `configure --webhook`.
- **403 message_allowance_exceeded**: the monthly 10,000 is used up, or no payment card is on the Zernio account.

---

<a id="فارسی"></a>

<div dir="rtl">

## فارسی

اینستاگرام از طریق [زرنیو](https://zernio.com) (یک API پولی) وصل می‌شود و به اپ توسعه‌دهندهٔ متا/فیسبوک نیازی نیست.
کاربران پنل هرگز کلمهٔ «زرنیو» را نمی‌بینند؛ فقط **اتصال اینستاگرام** را می‌بینند.

### کاربرد
پیام دایرکت و پاسخ خصوصی، پاسخ به کامنت، انتشار پست/ریلز/استوری/ریلز آزمایشی، فهرست اکانت‌ها و پست‌ها، آنالیز، و وبهوکی که پیام‌ها و کامنت‌های جدید را لحظه‌ای می‌رساند.

### تنظیم توسط صاحب سرور (یک‌بار، روی سرور)
۱. در داشبورد زرنیو یک کلید API بسازید.
۲. کلید را طوری وارد کنید که در تاریخچهٔ شل یا `ps` دیده نشود: آن را در فایلی که فقط root می‌خواند ذخیره کنید و دستور بخش انگلیسی بالا را اجرا کنید (بعد فایل را با `shred` پاک کنید).
   کلید رمزنگاری‌شده در دیتابیس ذخیره می‌شود. `--webhook` آدرس `PUBLIC_URL/hooks/zernio/` را با یک کلید امضای تصادفی ثبت می‌کند؛ هر وبهوک ورودی با HMAC بررسی و موارد تکراری حذف می‌شوند.
۳. پنل باید **دامنه با گواهی HTTPS معتبر** داشته باشد، وگرنه زرنیو نمی‌تواند وبهوک بفرستد.

### وصل کردن اکانت (در پنل)
**تنظیمات ← اتصال‌ها ← اتصال اینستاگرام** صفحهٔ ورود خود اینستاگرام را در زبانهٔ جدید باز می‌کند. صفحهٔ تأیید اینستاگرام نام اپ زرنیو را نشان می‌دهد (قابل پنهان کردن نیست). بعد از تأیید، زبانه بسته می‌شود و اکانت اضافه می‌شود؛ حداکثر ۲ اکانت اینستاگرام.

### محدودیت‌های مهم
- پیام دایرکت و پاسخ خصوصی: ۱۰٬۰۰۰ در ماه برای هر تیم زرنیو؛ پنل سقف روزانهٔ ۳۳۰ برای همهٔ اکانت‌های اینستاگرام می‌گذارد؛ پاسخ عمومی کامنت شمرده نمی‌شود.
- محدودیت درخواست (`429`): کل پنل به همان مدت (۵ ثانیه تا ۱ ساعت) تماس با زرنیو را متوقف می‌کند و کارهای صف منتظر می‌مانند.
- دایرکت دکمه‌دار: ۶۴۰ کاراکتر، عنوان دکمه ۲۰ کاراکتر. پاسخ خصوصی به غیرفالوور: فقط متن ساده، یک‌بار برای هر کامنت.
- رسانه: عکس ۸ مگابایت؛ ویدیو ۳۰۰ مگابایت (ریلز/کاروسل) و ۱۰۰ مگابایت (استوری)؛ ریلز ۱۵ دقیقه، کاروسل ۹۰ ثانیه، استوری ۶۰ ثانیه.
- ویرایش پست منتشرشده در اینستاگرام ممکن نیست؛ فقط پست‌های زمان‌بندی‌شده قابل ویرایش‌اند.
- انتشار در برابر تکرار محافظت می‌شود (شناسهٔ یک‌بارمصرف فرم + کلید idempotency زرنیو برای هر پست).

### عیب‌یابی
- **«نیاز به اتصال مجدد»**: نشست اینستاگرام منقضی شده؛ صاحب پنل در تنظیمات «اتصال مجدد» را بزند.
- **وبهوک نمی‌رسد**: گواهی دامنه را بررسی کنید (`curl -I https://your-domain/login/`) و دوباره `configure --webhook` را اجرا کنید.
- **خطای 403 message_allowance_exceeded**: سهمیهٔ ماهانهٔ ۱۰٬۰۰۰ تمام شده یا کارت پرداخت روی حساب زرنیو ثبت نیست.

</div>
