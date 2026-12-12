"""Server health seen from inside the containers: disk (media volume = the host disk), RAM, CPU load, queue, WhatsApp.
`snapshot()` feeds /healthz (no secrets) and `watch()` raises one bell notice per problem per day."""
import os
import shutil
from datetime import timedelta

DISK_MIN_FREE_PCT, RAM_MIN_FREE_MB, LOAD_PER_CPU = 10, 150, 2.0


def _mem():
    try:
        with open("/proc/meminfo") as f:
            m = {line.split(":")[0]: int(line.split()[1]) for line in f}
        return m.get("MemTotal", 0) // 1024, m.get("MemAvailable", 0) // 1024
    except (OSError, ValueError, IndexError):
        return 0, 0


def snapshot():
    from django.conf import settings
    from django.db import connection
    du = shutil.disk_usage(settings.MEDIA_ROOT if os.path.isdir(settings.MEDIA_ROOT) else "/")
    total, avail = _mem()
    try:
        load = os.getloadavg()[0]
    except OSError:
        load = 0.0
    try:
        connection.ensure_connection(); db = True
    except Exception:  # noqa: BLE001
        db = False
    from jobs.models import Job
    s = {"db": db, "disk_free_pct": round(du.free * 100 / du.total, 1) if du.total else 0, "disk_free_gb": round(du.free / 2**30, 1),
         "ram_total_mb": total, "ram_free_mb": avail, "load1": round(load, 2), "cpus": os.cpu_count() or 1,
         "jobs_failed": Job.objects.filter(status="failed").count() if db else None}
    s["problems"] = problems(s)
    return s


def problems(s):
    p = []
    if not s["db"]:
        p.append("db")
    if s["disk_free_pct"] < DISK_MIN_FREE_PCT:
        p.append("disk")
    if s["ram_total_mb"] and s["ram_free_mb"] < RAM_MIN_FREE_MB:
        p.append("ram")
    if s["load1"] > LOAD_PER_CPU * s["cpus"]:
        p.append("cpu")
    return p


TEXT = {"disk": ("فضای دیسک سرور رو به اتمام است", "کمتر از ۱۰٪ فضای دیسک آزاد است؛ پشتیبان‌های قدیمی یا فایل‌های اضافه را پاک کنید."),
        "ram": ("حافظهٔ سرور کم است", "کمتر از ۱۵۰ مگابایت رم آزاد است؛ ممکن است پنل کند شود. سرویس‌های اضافهٔ سرور را بررسی کنید."),
        "cpu": ("پردازندهٔ سرور زیر بار سنگین است", "بار پردازنده برای مدتی بالاست؛ اگر ادامه داشت، منابع سرور را افزایش دهید."),
        "db": ("پایگاه داده در دسترس نیست", "سرویس پایگاه داده پاسخ نمی‌دهد؛ direct-panel health را اجرا کنید.")}


def watch(now=None):
    from django.core.cache import cache
    from django.utils import timezone
    from core.models import Notice
    now = now or timezone.now()
    out = []
    for p in snapshot()["problems"]:
        if cache.add(f"health:{p}", 1, 24 * 3600):
            t, b = TEXT[p]
            Notice.objects.create(kind="info", title=t, body=b, expires=now + timedelta(days=2))
            out.append(p)
    return out


def view(request):
    """GET /healthz -> 200 {"ok": true} or 503 with the problem names. Numbers only for a logged-in superuser (no info leak)."""
    from django.http import JsonResponse
    s = snapshot()
    body = {"ok": not s["problems"], "problems": s["problems"]}
    if getattr(request, "user", None) and request.user.is_authenticated and request.user.is_superuser:
        body["detail"] = s
    return JsonResponse(body, status=200 if body["ok"] else 503)
