"""Instagram mirror: every direct message of the page (campaign, panel, typed in the Instagram app, received) is kept as a WaMsg row,
so the inbox shows the same conversation the phone shows. Live through webhooks; `igsync` fills what a webhook missed."""
import hashlib
import logging
import time
from datetime import datetime
from django.db import transaction
from django.db.models import Max
from automation.models import Contact, Outbound
from channels_ import zernio
from channels_.models import Account
from jobs.worker import Retry, handler
from .models import ReadMark, WaMsg

KIND = {"image": "image", "video": "video", "audio": "voice", "voice": "voice", "file": "doc", "sticker": "sticker"}


def _key(mid):   # Instagram ids are ~180 characters
    return "ig:" + hashlib.sha1(mid.encode(), usedforsecurity=False).hexdigest()


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def save(acc, person, conv, m, name="", username="", buttons=()):
    """One provider message -> one row. Returns (contact, created)."""
    mid, at = m.get("id"), m.get("sentAt") or m.get("createdAt")
    if not person or not mid or not at:
        return None, False
    at = _t(at)
    c, _ = Contact.objects.get_or_create(account=acc, external_id=str(person)[:64])
    ch = [k for k, v in (("name", name), ("username", username)) if v and not getattr(c, k)]
    for k, v in (("name", name), ("username", username)):
        if k in ch:
            setattr(c, k, str(v)[:120])
    if conv and c.conversation_id != str(conv)[:64]:
        c.conversation_id = str(conv)[:64]
        ch.append("conversation_id")
    mine = m.get("direction") == "outgoing"
    if not mine and (not c.last_inbound or at > c.last_inbound):
        c.last_inbound = at
        ch.append("last_inbound")
    if ch:
        c.save(update_fields=ch)
    text, att = m.get("message") or "", (m.get("attachments") or [{}])[0].get("type")
    via = ""
    if mine:
        via = "phone" if not m.get("sentVia") else "manual" if text and Outbound.objects.filter(contact=c, manual=True, text=text).exists() else "bot"
    if not text and not att:
        att = "file"
    row, new = WaMsg.objects.get_or_create(wa_id=_key(mid), defaults=dict(
        contact=c, mine=mine, at=at, via=via, status=1 if mine else 0, edited=bool(m.get("isEdited")), deleted=bool(m.get("isDeleted")),
        kind="story" if m.get("storyReply") or m.get("isStoryMention") else KIND.get(att, "doc") if att else "text",
        text=(text + "".join(f"\n🔘 {b.get('title', '')}" for b in buttons))[:4000]))
    return c, new


def on_event(ev):
    if ev.get("type") not in ("message.received", "message.sent"):
        return
    d = ev.get("data") or {}
    m, cv = d.get("object") or {}, d.get("conversation") or {}
    acc = Account.objects.filter(kind="ig", external_id=m.get("accountId") or (d.get("account") or {}).get("id") or "").first()
    if not acc:
        return
    who = d.get("sender") or {} if m.get("direction") == "incoming" else {}
    c, new = save(acc, cv.get("participantId") or (m.get("senderId") if m.get("direction") == "incoming" else ""), m.get("conversationId") or cv.get("id"), m,
         who.get("name", ""), who.get("username", ""), ((d.get("metadata") or {}).get("metaInteractive") or {}).get("buttons") or ())
    if new and m.get("direction") == "outgoing" and not m.get("sentVia"):   # the owner answered on the phone: the bot must not talk over it
        c.outbound.filter(status__in=("pending", "held"), manual=False).update(status="cancelled")


def sync(acc, full=False):
    """Light: the newest conversations whose last message we do not have yet. Full: every conversation the provider can list."""
    have = dict(WaMsg.objects.filter(contact__account=acc).values_list("contact__external_id").annotate(m=Max("at")))
    n = left = 0
    for cv in list(zernio.pages("/conversations", most=400 if full else 1, wait=full, accountId=acc.external_id, limit=50)):
        who, last = cv.get("participantId"), cv.get("updatedTime")
        if not who or not last or (not full and (n >= 25 or (have.get(who) and have[who] >= _t(last)))):
            continue
        n += 1
        c, mine = None, False
        for m in zernio.pages(f"/conversations/{cv['id']}/messages", most=20, wait=full, limit=50):
            with transaction.atomic():
                got, _ = save(acc, who, cv["id"], m, cv.get("participantName") or "", cv.get("participantUsername") or "")
            c, mine = got or c, m.get("direction") == "outgoing"
        if full:
            if c and mine:   # answered already: not «unread». An unanswered one stays unread on purpose
                ReadMark.objects.get_or_create(contact=c, tab="dm", defaults={"at": _t(last)})
            left += bool(c) and not mine
            time.sleep(0.4)
    return n, left


@handler("igsync", loose=True)
def igsync(_p):
    if not zernio.api_key():
        return
    for acc in Account.objects.filter(kind="ig", active=True):
        try:
            sync(acc)
        except (zernio.ZernioError, Retry) as e:   # the next run (3 minutes) continues
            logging.getLogger(__name__).warning("instagram sync: %s", e)
