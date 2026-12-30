import datetime as dt
from django.db import models
from .crypto import enc, dec


class Setting(models.Model):
    """Key/value store; secrets (Zernio key, webhook secret) are encrypted at rest."""
    key = models.CharField(max_length=40, primary_key=True)
    value = models.TextField()
    secret = models.BooleanField(default=False)

    @classmethod
    def get(cls, key, default=None):
        s = cls.objects.filter(key=key).first()
        return default if s is None else (dec(s.value) if s.secret else s.value)

    @classmethod
    def put(cls, key, value, secret=False):
        cls.objects.update_or_create(key=key, defaults={"value": enc(value) if secret else value, "secret": secret})


class Behavior(models.Model):
    """Singleton (pk=1): human-like reply settings."""
    debounce_s = models.PositiveIntegerField("صبر برای پایان تایپ کاربر (ثانیه)", default=12)
    delay_min_s = models.PositiveIntegerField("حداقل تأخیر پاسخ (ثانیه)", default=20)
    delay_max_s = models.PositiveIntegerField("حداکثر تأخیر پاسخ (ثانیه)", default=60)
    cps_min = models.FloatField("حداقل سرعت تایپ (حرف بر ثانیه)", default=4.0)
    cps_max = models.FloatField("حداکثر سرعت تایپ (حرف بر ثانیه)", default=8.0)
    gap_min_s = models.PositiveIntegerField("حداقل فاصلهٔ دو ارسال (ثانیه)", default=6)
    gap_max_s = models.PositiveIntegerField("حداکثر فاصلهٔ دو ارسال (ثانیه)", default=25)
    comment_delay_min_s = models.PositiveIntegerField("حداقل تأخیر پاسخ کامنت (ثانیه)", default=60)
    comment_delay_max_s = models.PositiveIntegerField("حداکثر تأخیر پاسخ کامنت (ثانیه)", default=300)
    burst_size = models.PositiveIntegerField("استراحت بعد از چند پاسخ", default=25)
    rest_min_m = models.PositiveIntegerField("حداقل استراحت (دقیقه)", default=10)
    rest_max_m = models.PositiveIntegerField("حداکثر استراحت (دقیقه)", default=25)
    work_start = models.TimeField("شروع ساعت کاری", default=dt.time(9, 0))
    work_end = models.TimeField("پایان ساعت کاری", default=dt.time(23, 30))
    paused = models.BooleanField(default=False)
    pause_until = models.DateTimeField(null=True, blank=True)
    save_before_expiry = models.BooleanField("قبل از بسته‌شدن پنجرهٔ ۲۴ ساعته حتماً ارسال شود", default=True)
    daily_cap = models.PositiveIntegerField("سقف پیام روزانهٔ هر اکانت", default=250)
    wa_daily_cap = models.PositiveIntegerField("سقف پیام روزانهٔ واتس‌اپ", default=150)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    CHAT_WAIT, CHAT_DELAY = 3, 0   # seconds; per channel in Setting wait_wa / delay_wa / wait_tg / delay_tg
    CHAT_CAP = 500                 # answers a day per account: a brake against loops, not a quota

    @classmethod
    def of(cls, kind):
        """Pace of one channel. Instagram: the stored human-like settings. WhatsApp/Telegram: fast, round the clock, no rests.
        The chat copy is never saved; only the global pause is shared."""
        b = cls.load()
        if kind not in ("wa", "tg"):
            return b
        wait, delay = cls.chat_speed(kind)
        return cls(debounce_s=wait, delay_min_s=delay, delay_max_s=delay, cps_min=50, cps_max=50, gap_min_s=0, gap_max_s=1,
                   burst_size=10**9, rest_min_m=0, rest_max_m=0, work_start=dt.time(0, 0), work_end=dt.time(23, 59, 59, 999999),
                   daily_cap=cls.CHAT_CAP, wa_daily_cap=cls.CHAT_CAP, paused=b.paused, pause_until=b.pause_until)

    @classmethod
    def chat_speed(cls, kind):
        return int(Setting.get(f"wait_{kind}", cls.CHAT_WAIT)), int(Setting.get(f"delay_{kind}", cls.CHAT_DELAY))


class Notice(models.Model):
    """Bell notifications. Created by `manage.py notify` (deploys) or later by the central admin panel."""
    KINDS = [("update", "به‌روزرسانی"), ("billing", "پرداخت"), ("info", "اطلاعیه")]
    kind = models.CharField(max_length=8, choices=KINDS, default="info")
    title = models.CharField(max_length=120)
    body = models.TextField(blank=True, max_length=600)
    url = models.CharField(max_length=200, blank=True)   # panel page it is about; opening that page also marks it read
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField(null=True, blank=True)
    read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created"]


class SecurityEvent(models.Model):
    """Who did what security-relevant thing, from where. Kept 90 days (pruned by the worker's sync job). No secrets, ever."""
    KINDS = [("login_ok", "ورود موفق"), ("login_fail", "ورود ناموفق"), ("lockout", "قفل ورود"), ("logout", "خروج"),
             ("setup", "ساخت سوپرادمین"), ("admin_add", "افزودن ادمین"), ("admin_del", "حذف ادمین"),
             ("update", "درخواست به‌روزرسانی"), ("import", "ورود فایل کمپین"), ("denied", "دسترسی رد شد")]
    kind = models.CharField(max_length=12, choices=KINDS, db_index=True)
    user = models.CharField(max_length=64, blank=True)
    ip = models.CharField(max_length=45, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at"]

    @classmethod
    def log(cls, kind, request=None, user="", detail=""):
        from core.redact import redact
        ip = ""
        if request is not None:
            ip = (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR", "")).split(",")[0].strip()[:45]
            user = user or (request.user.get_username() if getattr(request, "user", None) and request.user.is_authenticated else "")
        try:
            cls.objects.create(kind=kind, user=str(user)[:64], ip=ip, detail=redact(detail)[:200])
        except Exception:  # noqa: BLE001  logging must never break the action it records
            pass
