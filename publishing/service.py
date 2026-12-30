"""Post lifecycle: outcome from webhook/poll -> status; uploaded files are kept KEEP_H hours after the post time, then swept."""
import os
from django.conf import settings
from django.utils import timezone
from core.redact import redact
from jobs.worker import Retry, handler
from .models import ScheduledPost

MAX_AHEAD_H = 72  # panel decision: schedule between 1 h and 72 h ahead
MIN_AHEAD_MIN = 60


def remove_files(sp):
    for p in [*sp.media, sp.cover] if sp.cover else sp.media:
        try:
            os.remove(os.path.join(settings.MEDIA_ROOT, os.path.basename(p)))
        except OSError:
            pass
    sp.media, sp.cover = [], ""


KEEP_H = 24  # published/failed media stay this long (Instagram may re-fetch, the owner can still preview), then sweep() deletes them


def finish(sp, status, error=""):
    if sp.status != "scheduled":
        return
    sp.status, sp.error = status, redact(error)[:500]
    sp.save(update_fields=["status", "error"])


def sweep(now):
    """Delete files of posts finished more than KEEP_H ago (due_at is when Instagram got them). Called hourly by the worker."""
    from datetime import timedelta
    n = 0
    for sp in ScheduledPost.objects.exclude(status="scheduled").filter(due_at__lt=now - timedelta(hours=KEEP_H)).exclude(media=[], cover=""):
        remove_files(sp)
        sp.save(update_fields=["media", "cover"])
        n += 1
    return n


def on_event(typ, post_id, obj=None):
    sp = ScheduledPost.objects.filter(zernio_post_id=post_id).first() if post_id else None
    if not sp:
        return
    if typ == "post.published":
        finish(sp, "published")
    elif typ in ("post.failed", "post.partial"):
        err = str((obj or {}).get("error") or (obj or {}).get("platforms") or "انتشار ناموفق بود")
        finish(sp, "failed", err)


def poll(get_post, now, grace_min=15):
    """Fallback when a webhook was missed: ask Zernio about posts well past their time."""
    from datetime import timedelta
    for sp in ScheduledPost.objects.filter(status="scheduled", due_at__lt=now - timedelta(minutes=grace_min)).exclude(zernio_post_id=""):
        try:
            st = str(get_post(sp.zernio_post_id).get("status", "")).lower()
        except Exception:
            continue
        if st == "published":
            finish(sp, "published")
        elif st in ("failed", "partial"):
            finish(sp, "failed", "انتشار ناموفق بود")


@handler("post_submit")
def submit_later(p):
    """The provider was busy when the post was scheduled: keep trying until its time comes."""
    from core.views import _perr, submit_post
    sp = ScheduledPost.objects.filter(pk=p["id"], status="scheduled", zernio_post_id="").first()
    if not sp:
        return
    if timezone.now() > sp.due_at:
        return finish(sp, "failed", "تا زمان انتشار، اینستاگرام پاسخ نداد")
    try:
        submit_post(sp)
    except Retry:
        raise
    except Exception as e:  # noqa: BLE001
        finish(sp, "failed", _perr(e, 500))
