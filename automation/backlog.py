"""Comments nobody answered. Rows are released one at a time, only while nothing newer is waiting, so new people always come first.
Instagram allows a DM from a comment for 7 days; an older comment gets a public reply inviting the person to send the keyword."""
import random
from datetime import timedelta
from django.core.cache import cache
from django.db.models import F
from django.utils import timezone
from . import engine, humanize
from .models import Backlog, Contact, Outbound, Rule, Run

DM_WINDOW = timedelta(days=6, hours=20)
SHARE = 0.7            # of the daily cap; the rest stays free for new people
PUBLIC_PER_DAY = 120   # repeated public replies are what Instagram punishes first
GAP_DM, GAP_PUBLIC = (90, 150), (300, 480)
INVITE = ["سلام 🌷 کلمه «{k}» را برایمان دایرکت کنید تا جزئیات کامل ارسال شود",
          "ممنون از کامنت شما 🙏 برای دریافت شرایط، «{k}» را دایرکت کنید",
          "سلام، اگر هنوز جواب نگرفته‌اید لطفاً «{k}» را به دایرکت پیج بفرستید 📩",
          "برای ارسال اطلاعات کامل، کلمه «{k}» را در دایرکت بنویسید ✨",
          "سلام و وقت بخیر 🌹 «{k}» را دایرکت کنید تا همان لحظه راهنمایی ارسال شود"]


def release(b, now, daily_max):
    if b.paused or not humanize.is_open(now, b):
        return
    day = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    for rid in Backlog.objects.filter(status="queued").order_by().values_list("rule", flat=True).distinct():
        r = Rule.objects.select_related("account").get(pk=rid)
        acc, k = r.account, f"backlog:{r.account_id}"
        if not (r.active and acc.active and "comment" in r.triggers()) or cache.get(k) or (acc.rest_until and acc.rest_until > now):
            continue
        if Outbound.objects.filter(contact__account=acc, status="pending").exists():
            continue
        sent = Outbound.objects.filter(contact__account__kind="ig", status="sent", manual=False, sent_at__gte=day).count()
        if sent >= int(min(b.daily_cap, daily_max) * SHARE):
            continue
        for _ in range(50):
            gap = _next(r, now, day)
            if gap is None:
                break
            if gap:
                cache.set(k, 1, int(random.uniform(*gap)))
                break


def _next(r, now, day):
    """Release one row. Returns the pause after it, 0 for a skipped row, None when nothing can go now."""
    from .handlers import _comment_dm
    q = Backlog.objects.filter(rule=r, status="queued")
    row = q.filter(commented_at__gt=now - DM_WINDOW).order_by("commented_at").first()   # nearest deadline first
    dm = row is not None
    if not dm:
        if Backlog.objects.filter(rule=r, status="public", done_at__gte=day).count() >= PUBLIC_PER_DAY or not r.keywords or "dm" not in r.triggers():
            return None
        row = q.order_by("-commented_at").first()
        if row is None:
            return None

    def done(st):
        Backlog.objects.filter(pk=row.pk).update(status=st, done_at=now)
    c, _ = Contact.objects.get_or_create(account=r.account, external_id=row.user_id, defaults={"username": row.username})
    if c.human or c.opted_out or c.outbound.exclude(status__in=("failed", "cancelled")).exists():   # answered meanwhile
        done("skipped")
        return 0
    if dm:
        text, extra, owed = _comment_dm(r, c, engine.render(engine.variant(r.messages), c))
        if r.buttons:
            c.state.update(flow_rule=r.id, flow_btns=[x["title"] for x in r.buttons], **({"links_rule": r.id} if owed else {}))
            c.save(update_fields=["state"])
        run = Run.objects.create(rule=r, contact=c, event_id=f"backlog:{row.comment_id}")
        Outbound.objects.create(contact=c, run=run, action="private_reply", text=text, extra=extra, comment_id=row.comment_id,
                                due_at=now, deadline=row.commented_at + timedelta(days=7) - timedelta(hours=1))
        Rule.objects.filter(pk=r.pk).update(hits=F("hits") + 1)
        done("dm")
        return GAP_DM
    # no Run here: when the person sends the keyword they must get the campaign, not the "already sent" reminder
    Outbound.objects.create(contact=c, action="public_reply", text=random.choice(INVITE).format(k=r.keywords[0]), comment_id=row.comment_id, due_at=now)
    done("public")
    return GAP_PUBLIC
