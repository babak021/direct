"""Turns reply items into timed Outbound rows that look human."""
import random
from datetime import datetime, timedelta
from django.utils import timezone


def _tz():
    return timezone.get_default_timezone()   # TIME_ZONE from .env (installer --tz); work hours are local to it


def is_open(t, b):
    lt = t.astimezone(_tz()).time()
    if b.work_start <= b.work_end:
        return b.work_start <= lt <= b.work_end
    return lt >= b.work_start or lt <= b.work_end  # overnight shift


def next_open(t, b, rnd=random):
    if is_open(t, b):
        return t
    tz = _tz()
    lt = t.astimezone(tz)
    for d in range(2):
        start = datetime.combine((lt + timedelta(days=d)).date(), b.work_start, tz)
        if start > lt:
            return start + timedelta(seconds=rnd.uniform(0, 600))
    return t


def typing_time(text, b, rnd=random):
    return len(text or "") / rnd.uniform(b.cps_min, b.cps_max)


# What one message can hold. Telegram counts UTF-16 units; WhatsApp takes 65,536 (room is left for the link added at send time).
TEXT_MAX = {"tg": 4096, "wa": 60000}


def split(text, cap):
    """The whole text in as few messages as needed, cut at a paragraph, line, sentence or word."""
    out = []
    while len(text.encode("utf-16-le")) > cap * 2:
        head = text.encode("utf-16-le")[:cap * 2].decode("utf-16-le", "ignore")   # never half an emoji
        cut = next((i + len(s) for s in ("\n\n", "\n", ". ", "؟ ", " ") if (i := head.rfind(s)) > len(head) // 2), len(head))
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [x for x in [*out, text] if x]


def split_items(items, kind):
    """A text longer than the messenger accepts becomes several messages; buttons stay under the last one."""
    out = []
    for it in items:
        parts = split(it["text"], TEXT_MAX[kind]) if kind in TEXT_MAX and it.get("text") else []
        out += [{**it, "text": p, "extra": {}} for p in parts[:-1]] + [{**it, "text": parts[-1]} if parts else it]
    return out


def plan(items, contact, b, now, deadline, instant=False, comment=False, rnd=random):
    """items: [{action,text,comment_id,extra}] -> unsaved Outbound list (bubbles in order)."""
    from .models import Outbound
    out, t = [], now
    for i, it in enumerate(split_items(items, contact.account.kind)):
        tt = typing_time(it.get("text"), b, rnd)
        if instant:
            t = t + timedelta(seconds=rnd.uniform(2, 5))
        elif i == 0:
            lo, hi = (b.comment_delay_min_s, b.comment_delay_max_s) if comment else (b.delay_min_s, b.delay_max_s)
            t = t + timedelta(seconds=rnd.uniform(lo, hi))
        else:
            t = t + timedelta(seconds=tt + rnd.uniform(1, 4))
        out.append(Outbound(contact=contact, seq=i, deadline=deadline, due_at=t,
                            typing_at=t - timedelta(seconds=min(max(tt, 2), 20)), **it))
    if out and not instant and not is_open(out[0].due_at, b):
        shift = next_open(out[0].due_at, b, rnd) - out[0].due_at
        for o in out:
            o.due_at += shift
            o.typing_at += shift
    for o in out:
        if o.deadline and o.due_at > o.deadline:
            if b.save_before_expiry:
                o.due_at = o.deadline - timedelta(seconds=rnd.uniform(300, 900))
                o.typing_at = o.due_at - timedelta(seconds=10)
            else:
                o.status = "expired"
    return out
