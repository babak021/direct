"""Job handlers: event (normalise) -> think (decide, debounced) -> pace (send humanly)."""
import os
import random
from datetime import timedelta
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from channels_ import telegram, whatsapp, zernio
from channels_.models import Account
from core.models import Behavior, Setting
from core.redact import redact
from jobs.models import Job, enqueue
from jobs.worker import Retry, handler
from . import ai, backlog, engine, flow as flowmod, gate, humanize
from .models import Contact, Inbound, Outbound, Rule, Run

def _idem(o):
    """Zernio idempotency key: unique per install too (ids restart at 1 after a reinstall on the same Zernio team)."""
    import hashlib
    return f"out:{hashlib.sha256(settings.SECRET_KEY.encode()).hexdigest()[:10]}:{o.id}"


ZERNIO_DAILY_MAX = 330  # 10,000 outbound DMs per month / 30 days (docs.zernio.com/pricing/inbox)

STOP_WORDS = {"لغو", "stop", "استاپ"}


# ---------- normalise -------------------------------------------------------
def _h(obj):
    """Stable key for an event without an id (never 'None': that would drop every later id-less event as a duplicate)."""
    import hashlib
    import json
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:40]


def _zernio(ev):
    """Return list of dicts {account, sender, name, username, conv, kind, text, comment_id, media_id, ext}.
    Accepts v2 (type/data.object) and v1 (event/message) payload shapes."""
    typ = ev.get("type") or ev.get("event") or ""
    data = ev.get("data") or {}
    obj = data.get("object") or ev.get("message") or ev.get("comment") or {}
    acc_id = ((ev.get("account") or {}).get("accountId") or data.get("accountId") or obj.get("accountId")
              or (data.get("account") or {}).get("accountId") or (data.get("account") or {}).get("id"))   # v2 comments: data.account.id only
    if typ.startswith("account."):
        a = ev.get("account") or data.get("object") or {}
        Account.objects.filter(external_id=a.get("accountId") or a.get("id") or "").update(
            active=typ == "account.connected")
        return []
    if typ.startswith("post."):
        from publishing import service
        po = obj or ev.get("post") or data.get("post") or {}
        service.on_event(typ, po.get("id") or data.get("postId") or "", po)
        return []
    acc = Account.objects.filter(external_id=acc_id, active=True).first() if acc_id else None
    if not acc:
        return []
    if typ == "message.received":
        if obj.get("direction", "incoming") != "incoming":
            return []
        sender = obj.get("senderId") or (obj.get("sender") or {}).get("id")
        kind = "story_mention" if obj.get("isStoryMention") else "story_reply" if obj.get("storyReply") else "dm"
        return [dict(account=acc, sender=sender, name=obj.get("senderName") or (obj.get("sender") or {}).get("name", ""),
                     username=(obj.get("sender") or {}).get("username", ""),
                     conv=obj.get("conversationId") or (ev.get("conversation") or {}).get("id", ""),
                     kind=kind, text=obj.get("message") or obj.get("text") or "", comment_id="", media_id="",
                     ext=f"zm:{obj.get('id') or _h(obj)}")]
    if typ == "comment.received":
        frm = obj.get("from") or obj.get("author") or {}
        if frm.get("isOwner"):
            return []
        return [dict(account=acc, sender=frm.get("id"), name=frm.get("name") or "", username=frm.get("username") or "",
                     conv="", kind="live" if data.get("isLive") else "comment", text=obj.get("message") or obj.get("text") or "",
                     comment_id=obj.get("id") or "", media_id=(data.get("post") or {}).get("platformPostId", ""),
                     ext=f"zc:{obj.get('id') or _h(obj)}")]
    if typ in ("message.sent", "message.failed"):
        return []
    return []


def _wa(ev):
    acc = Account.objects.filter(kind="wa", active=True).first()
    if not acc or not ev.get("jid"):
        return []
    return [dict(account=acc, sender=ev["jid"], name=ev.get("name") or "", username="", conv=ev["jid"], kind="dm",
                 text=ev.get("text") or "", comment_id="", media_id="", ext=f"wa:{ev.get('id')}", wa_msg_id=ev.get("id"))]


def _tg(account_id, ev):
    acc = Account.objects.filter(pk=account_id, kind="tg", active=True).first()
    m = ev.get("message") or {}
    text = m.get("text") or ""
    if ev.get("callback_query"):
        cq = ev["callback_query"]
        m, text = cq.get("message") or {}, cq.get("data") or ""
        m = {**m, "from": cq.get("from") or {}}
    if not acc or not m.get("chat") or (m.get("chat") or {}).get("type") != "private":
        return []
    u = m.get("from") or {}
    return [dict(account=acc, sender=str(m["chat"]["id"]), name=" ".join(filter(None, [u.get("first_name"), u.get("last_name")])),
                 username=u.get("username") or "", conv=str(m["chat"]["id"]), kind="dm", text=text,
                 comment_id="", media_id="", ext=f"tg:{acc.id}:{ev.get('update_id')}")]


@handler("event")
def on_event(p):
    src, ev = p["src"], p["ev"]
    if src == "zernio":
        from inbox import ig
        try:
            with transaction.atomic():
                ig.on_event(ev)
        except Exception:  # noqa: BLE001  the mirror must never stop an answer
            import logging
            logging.getLogger(__name__).exception("instagram mirror failed")
    items = _zernio(ev) if src == "zernio" else _wa(ev) if src == "wa" else _tg(p.get("account"), ev)
    now = timezone.now()
    for it in items:
        if not it["sender"]:
            continue
        c, _ = Contact.objects.get_or_create(account=it["account"], external_id=str(it["sender"])[:64])
        c.name = c.name or str(it["name"] or "")[:120]       # provider strings are untrusted: never longer than the column
        c.username = c.username or str(it["username"] or "")[:120]
        if it["conv"]:
            c.conversation_id = str(it["conv"])[:64]
        if it["account"].kind == "wa" and not c.phone:
            c.phone = ("+" + str(it["sender"]).split("@")[0])[:20]
        if it["kind"] not in ("comment", "live"):   # only a real message opens the 24-hour chat window
            c.last_inbound = now
        # only the fields this handler owns: a full save would undo a handoff/opt-out/flow state written at the same moment
        c.save(update_fields=["name", "username", "conversation_id", "phone", "last_inbound"])
        try:
            with transaction.atomic():
                Inbound.objects.create(contact=c, kind=it["kind"], text=it["text"], comment_id=it["comment_id"],
                                       media_id=it["media_id"], external_id=it["ext"][:160], wa_msg_id=str(it.get("wa_msg_id") or "")[:64])
        except IntegrityError:
            continue
        due = now + timedelta(seconds=Behavior.of(it["account"].kind).debounce_s)
        # skip a think job another worker is running right now: it cannot see this message, so a new one must be queued
        pend = Job.objects.select_for_update(skip_locked=True).filter(kind="think", status="queued", payload__contact=c.id).first()
        if pend:  # user still typing: push the decision back
            pend.run_at = due
            pend.save(update_fields=["run_at"])
        else:
            enqueue("think", {"contact": c.id}, run_at=due)


# ---------- decide ----------------------------------------------------------
def _deadline(c, kind):
    if c.account.kind != "ig":
        return None
    if kind in ("comment", "live"):
        return timezone.now() + timedelta(days=7) - timedelta(hours=1)
    return c.last_inbound + timedelta(hours=24) - timedelta(minutes=10) if c.last_inbound else None


def _repeat_blocked(rule, c):
    """Always once per person; a repeat is answered by a single short reminder (see _remind)."""
    return Run.objects.filter(rule=rule, contact=c, status__in=["queued", "sent"]).exists()


def _remind(rule, c, b, kind, comment_id):
    """One reminder per person per campaign, never more (no spam loop)."""
    if c.state.get(f"reminded_{rule.id}"):
        return
    c.state[f"reminded_{rule.id}"] = True
    c.save(update_fields=["state"])
    text = engine.reminder_for(rule, c)
    if kind in ("comment", "live") and c.account.kind == "ig":
        items = [{"action": "private_reply", "text": text, "comment_id": comment_id}]
    else:
        items = [{"action": "dm", "text": text}]
    _queue(c, items, b, kind, rule.instant)


def _asked_for(rules, c, dms):
    """WhatsApp/Telegram: the template whose keyword this person sent. The word alone brings it every time; a sentence that
    merely contains it only the first time, so a normal conversation does not repeat the template."""
    rules = [r for r in rules if "dm" in r.triggers() and r.keywords]
    alone = next((r for r in rules for i in dms if engine.is_keyword(r, i.text)), None)
    got, text = c.state.get("tpl_sent") or [], " ".join(i.text for i in dms)
    return alone or next((r for r in rules if engine.matches(r, text) and r.name not in got and not _repeat_blocked(r, c)), None)


def _queue(c, items, b, kind, instant, run=None, deadline=None):
    rows = humanize.plan(items, c, b, timezone.now(), deadline or _deadline(c, kind), instant=instant,
                         comment=kind in ("comment", "live"))
    for r in rows:
        r.run = run
        # one campaign can serve several inbox tabs: remember which one this answer belongs to
        r.extra = {**(r.extra or {}), "tab": "story" if kind.startswith("story") else "comment" if kind in ("comment", "live") else "dm"}
    Outbound.objects.bulk_create(rows)
    _never_sent([r for r in rows if r.status == "expired"])
    if rows and c.account.kind in ("wa", "tg"):   # do not wait for the next pacer tick
        enqueue("pace", {}, run_at=rows[0].due_at)


def _never_sent(rows):
    """The campaign did not reach the person: their next keyword must bring it, not «already sent»."""
    Run.objects.filter(pk__in=[r.run_id for r in rows if r.run_id and r.seq == 0]).update(status="failed")


def _handoff(c, text):
    """Stop the bot for this contact and tell the operator (bell + unread badge show it).
    An answer already on its way still goes out: a quick second message must not cost the person the first reply."""
    if c.human:
        return
    c.human = True
    c.save(update_fields=["human"])
    _alert(c, text)


def _alert(c, text):
    from core.models import Notice
    if Notice.objects.filter(read=False, url=c.chat_url()).exists():
        return
    label = {"wa": "واتس‌اپ", "tg": "تلگرام"}.get(c.account.kind, "اینستاگرام")
    who = next((x for x in (c.name, c.username, c.phone) if any(ch.isalnum() for ch in x or "")), "مخاطب بدون نام")   # some people are named "."
    Notice.objects.create(kind="info", title=f"پیام بی‌پاسخ {label} از {who[:50]}", body=(text or "")[:300], url=c.chat_url())


@handler("ai", loose=True)
def ai_answer(p):
    """Its own job, outside any transaction: the model may need a minute or more."""
    c = Contact.objects.select_related("account").filter(pk=p["contact"]).first()
    if not c or c.human or c.opted_out:
        return
    began = timezone.now()
    _typing_now(c)
    try:
        ans = ai.reply(c.account.kind, p["text"], c)
    except Exception as e:  # provider down or key wrong: never loop, tell the operator
        import logging
        logging.getLogger(__name__).warning("ai reply failed: %s", redact(e))
        ans = ""
    if not ans:
        return _alert(c, p["text"])
    c.refresh_from_db(fields=["human", "opted_out"])
    if c.human or c.opted_out or c.outbound.filter(manual=True, created__gte=began).exists():   # a person took over meanwhile
        return
    _queue(c, [{"action": "dm", "text": ans}], Behavior.of(c.account.kind), "dm", False, deadline=timezone.now() + timedelta(hours=6))


@handler("think")
def think(p):
    c = Contact.objects.select_related("account").get(pk=p["contact"])
    with transaction.atomic():
        new = list(Inbound.objects.select_for_update().filter(contact=c, processed=False).order_by("created"))
        Inbound.objects.filter(pk__in=[i.pk for i in new]).update(processed=True)
    if not new:
        return
    b = Behavior.of(c.account.kind)
    last = engine.norm(new[-1].text)
    if last in STOP_WORDS and not c.human:   # with a human operator «لغو» is just a word in the chat
        if not c.opted_out:
            c.opted_out = True
            c.save(update_fields=["opted_out"])
            if c.account.kind != "ig" or c.conversation_id:
                _queue(c, [{"action": "dm", "text": "لغو شد. دیگر پیام خودکار دریافت نمی‌کنید."}], b, "dm", True)
        return
    if c.opted_out:
        return
    Rule.wake()
    rules = list(Rule.objects.filter(account=c.account, active=True))
    first_ever = not Inbound.objects.filter(contact=c, created__lt=new[0].created).exists()
    # comments: one decision per comment; DMs: merged into one
    comments = [i for i in new if i.kind in ("comment", "live")]
    dms = [i for i in new if i.kind not in ("comment", "live")]
    chat = c.account.kind in ("tg", "wa")
    asked = _asked_for(rules, c, dms) if chat else None
    if c.human and not asked:   # handed to a person: the bot is silent, except for a template asked for by its keyword
        return
    jobs = [(i.kind, i.text, i.media_id, i.comment_id, i.external_id) for i in comments]
    if dms:
        kind = dms[-1].kind if dms[-1].kind in ("story_reply", "story_mention") else ("welcome" if first_ever else "dm")
        jobs.append((kind, " ".join(dict.fromkeys(i.text for i in dms)), "", "", dms[-1].external_id))
    if c.account.kind == "wa" and dms and dms[-1].wa_msg_id:
        c.state["last_wa_msg"] = dms[-1].wa_msg_id
        c.save(update_fields=["state"])
    for kind, text, media_id, comment_id, ev_id in jobs:
        grule = next((r for r in rules if r.id == c.state.get("gate_rule")), None) if c.state.get("gate_rule") else None
        if grule and kind not in ("comment", "live"):
            if gate.is_tap(text, grule.follow_gate):
                _gate_tap(c, grule, b, ev_id)
                continue
            if c.state.get("gate_btns"):  # they answered the plain-text opener: now buttons are allowed
                btns = c.state.pop("gate_btns")
                c.save(update_fields=["state"])
                _queue(c, [{"action": "dm", "text": engine.render(gate.pick((grule.follow_gate or {}).get("ask"), gate.DEFAULT_ASK), c),
                            "extra": {"buttons": btns}}], b, "dm", False)
                continue
            if engine.is_keyword(grule, text):   # typed the keyword again instead of tapping: the campaign was not delivered yet
                _gate_tap(c, grule, b, ev_id)
                continue
        if kind not in ("comment", "live") and (c.state.get("links_rule") or c.state.get("voice_rule")):
            # they wrote back after a comment reply: send the rest of the campaign (buttons, voice) right away
            by_id = {r.id: r for r in rules}
            links, voiced = by_id.get(c.state.pop("links_rule", None)), by_id.get(c.state.pop("voice_rule", None))
            c.save(update_fields=["state"])
            rest = [{"action": "dm", "text": "این هم لینک‌ها 👇", "extra": {"buttons": links.buttons}}] if links and links.buttons else []
            rest += _voice_items(voiced) if voiced else []
            if rest:
                _queue(c, rest, b, "dm", True)
                continue
        stepped = None
        if kind not in ("comment", "live"):
            fr = next((r for r in rules if r.id == c.state.get("flow_rule")), None)
            stepped = flowmod.step(fr, c.state, text) if fr else None
        if stepped:
            c.state["flow_btns"] = [b["title"] for b in stepped["buttons"]]
            c.save(update_fields=["state"])
            _queue(c, [{"action": "dm", "text": engine.render(stepped["text"], c), "extra": {"buttons": stepped["buttons"]} if stepped["buttons"] else {}}],
                   b, kind, False)
            continue
        rule = asked or engine.pick(rules, kind, text, media_id)   # a keyword in the very first message beats the welcome text
        got = c.state.get("tpl_sent") or []   # names, kept on the contact: a template that was deleted and made again is not sent twice either
        if rule and chat and not asked and Setting.get(f"mode_{c.account.kind}") == "ai" and (rule.name in got or _repeat_blocked(rule, c)):
            rule = None   # the model answers instead; only the keyword itself brings a WhatsApp/Telegram template back
        if kind in ("dm", "welcome") and chat and not asked and Setting.get(f"mode_{c.account.kind}") != "ai":
            # template mode: after the first template, any message that asks for no other one goes to a human
            if not rule or got or Run.objects.filter(contact=c, rule__account=c.account).exists():
                _handoff(c, text)
                continue
        if not rule and kind in ("dm", "welcome") and c.account.kind in ("tg", "wa") and Setting.get(f"mode_{c.account.kind}") == "ai":
            enqueue("ai", {"contact": c.id, "text": text})
            continue
        if not rule:
            continue
        if not asked and _repeat_blocked(rule, c):
            if engine.is_keyword(rule, text):   # a sentence that merely contains the word is conversation: never a reminder
                _remind(rule, c, b, kind, comment_id)
            continue
        try:
            with transaction.atomic():
                run = Run.objects.create(rule=rule, contact=c, event_id=ev_id)
        except IntegrityError:
            continue
        if chat:
            c.state["tpl_sent"] = list(dict.fromkeys([*got, rule.name]))
            c.save(update_fields=["state"])
        if rule.require_follow and c.account.kind == "ig":
            if _gate_first(c, rule, b, kind, comment_id, run):
                continue
        msg = engine.render(engine.variant(rule.messages), c)
        items = []
        if kind in ("comment", "live") and c.account.kind == "ig":
            if msg or rule.voice:
                items += comment_items(rule, c, msg, comment_id)
            pub = engine.variant(rule.public_replies)
            if pub:
                items.append({"action": "public_reply", "text": engine.render(pub, c), "comment_id": comment_id})
        else:
            items = _content_items(rule, c, msg)
        if items:
            _queue(c, items, b, kind, rule.instant, run)
            Rule.objects.filter(pk=rule.pk).update(hits=F("hits") + 1)


def _voice_items(rule):
    return [{"action": "voice", "text": "", "extra": {"voice": rule.voice_stem()}}] if rule.voice else []


def _content_items(rule, c, msg):
    """Everything a campaign or template sends in a chat: texts, then voice, then files. Each part stands alone; none needs a text."""
    items = [{"action": "dm", "text": x.strip(), "extra": {}} for x in msg.split("\n---\n") if x.strip()]
    if items:
        if rule.buttons:
            items[-1]["extra"]["buttons"] = rule.buttons
        if rule.attachment_url:
            items[-1]["extra"]["attachment"] = rule.attachment_url
        if rule.buttons and rule.flow:
            c.state.update(flow_rule=rule.id, flow_btns=[b["title"] for b in rule.buttons])
            c.save(update_fields=["state"])
    items += _voice_items(rule)
    if rule.files:
        from inbox.files import pick
        items += [f.item() for f in pick(rule.files)]
    return items


def comment_items(rule, c, msg, comment_id):
    """The DM part of a comment answer. Instagram allows ONE text message per comment, so a voice can follow at once only if the
    person's 24-hour chat window is open; otherwise the text says so and the voice goes out the moment they write back.
    A voice-only campaign sends no text at all in an open chat; to a stranger that one line is the whole first message."""
    talk = bool(c.conversation_id) and engine.window_open(c)
    if talk and not msg:
        for k in ("links_rule", "voice_rule"):
            c.state.pop(k, None)
        c.save(update_fields=["state"])
        return _voice_items(rule)
    wait = bool(rule.voice) and not talk
    note = "\n\n🎧 برای دریافت پیام صوتی، یک پیام بفرستید" if wait else ""
    if len(msg) + len(note) > (640 if rule.buttons else 1000):
        note = ""
    text, extra, owed = _comment_dm(rule, c, (msg + note).strip())
    if rule.buttons:
        c.state.update(flow_rule=rule.id, flow_btns=[x["title"] for x in rule.buttons])
    for k, on in (("links_rule", owed), ("voice_rule", wait)):
        c.state.pop(k, None)
        if on:
            c.state[k] = rule.id
    c.save(update_fields=["state"])
    return [{"action": "private_reply", "text": text, "comment_id": comment_id, "extra": extra}, *([] if wait else _voice_items(rule))]


def _comment_dm(rule, c, msg):
    """(text, extra, buttons still owed). Text and real buttons in one message, for everybody: whether a commenter follows the page is
    unknown until they write, and Instagram accepts buttons for them (checked live). A refusal is handled by _dm_refused."""
    if not rule.buttons:
        return msg, {}, False
    if len(msg) <= 640:
        return msg, {"buttons": rule.buttons}, False
    return msg + "\nبرای دریافت دکمه‌ها یک پیام بده", {}, True   # Instagram's limit for a text with buttons


def _dm_refused(o, rest):
    """Instagram refused the DM of a comment: never claim «sent to your direct»; invite the person to send the keyword instead."""
    r = o.run.rule if o.run_id else None
    pub = next((x for x in rest if x.action == "public_reply"), None)
    if not r or not r.keywords or "dm" not in r.triggers():
        if pub:
            pub.status = "cancelled"
            pub.save(update_fields=["status"])
        return
    text = random.choice(backlog.INVITE).format(k=r.keywords[0])
    if pub:
        pub.text = text
        pub.save(update_fields=["text"])
    else:
        Outbound.objects.create(contact=o.contact, action="public_reply", text=text, comment_id=o.comment_id, extra={"tab": "comment"}, due_at=timezone.now())


def _follow_state(c):
    try:
        return zernio.is_follower(c.account.external_id, c.external_id)
    except Exception:
        return None  # unknown -> caller decides (fail open after a tap)


def _profile_url(c):
    return f"https://instagram.com/{c.account.username}" if c.account.username else ""


def _gate_first(c, rule, b, kind, comment_id, run):
    """Return True when the real message must wait (a follow request was queued instead)."""
    g = rule.follow_gate or {}
    st = _follow_state(c)
    if gate.decide(st, tapped=False) == "deliver":
        return False
    c.state.update(gate_rule=rule.id, gate_kind=kind)
    c.save(update_fields=["state"])
    text = engine.render(gate.pick(g.get("ask"), gate.DEFAULT_ASK), c)
    btns = gate.confirm_buttons(g, _profile_url(c))
    if kind in ("comment", "live"):
        # Instagram refuses buttons in a private reply to a non-follower: open with plain text, buttons come after the first message
        items = [{"action": "private_reply", "text": text + "\nبرای ادامه یک پیام بفرست", "comment_id": comment_id}]
        c.state["gate_btns"] = btns
        c.save(update_fields=["state"])
    else:
        items = [{"action": "dm", "text": text, "extra": {"buttons": btns}}]
    _queue(c, items, b, kind, rule.instant, run)
    Rule.objects.filter(pk=rule.pk).update(hits=F("hits") + 1)
    return True


def _gate_tap(c, rule, b, ev_id):
    g = rule.follow_gate or {}
    st = _follow_state(c)
    act = gate.decide(st, tapped=True)
    if act == "again":
        text = engine.render(gate.pick(g.get("again"), gate.DEFAULT_AGAIN), c)
        _queue(c, [{"action": "dm", "text": text, "extra": {"buttons": gate.confirm_buttons(g, _profile_url(c))}}], b, "dm", False)
        return
    c.state.pop("gate_rule", None)
    c.save(update_fields=["state"])
    msg = engine.render(engine.variant(rule.messages), c)
    items = _content_items(rule, c, msg)
    if items:
        _queue(c, items, b, "dm", rule.instant)


# ---------- send (pacer) ----------------------------------------------------
def _wa_sent(o, res):
    """Remember WhatsApp's message id so the mirror shows this send once, labelled bot/manual."""
    wid = res.get("id") if isinstance(res, dict) else None
    if not wid:
        return
    from inbox.models import WaMsg
    Outbound.objects.filter(pk=o.pk).update(extra={**(o.extra or {}), "wa_id": wid})
    WaMsg.objects.filter(wa_id=wid).update(via="manual" if o.manual else "bot")


def _send_media(o, tag):
    """One voice note, photo or PDF as its own message."""
    c, acc, x = o.contact, o.contact.account, o.extra or {}
    is_voice = o.action == "voice"
    rel = x["voice"] if is_voice else x["path"]
    full = os.path.join(settings.MEDIA_ROOT, rel)
    if acc.kind == "ig":
        zernio.send_dm(acc.external_id, c.conversation_id, "", attachment=f"{settings.PUBLIC_URL}/media/{rel}{'.m4a' if is_voice else ''}", tag=tag, idem=_idem(o))
    elif acc.kind == "wa":
        _wa_sent(o, whatsapp.send_voice(c.external_id, full + ".ogg") if is_voice else whatsapp.send_file(c.external_id, x["kind"], full, x["name"], x.get("meta")))
    elif is_voice:
        telegram.send_voice(acc, c.external_id, full + ".ogg")
    else:
        telegram.send_file(acc, c.external_id, x["kind"], full, x["name"])


def _send(o):
    c, acc = o.contact, o.contact.account
    x = o.extra or {}
    tag = "HUMAN_AGENT" if o.manual and not engine.window_open(c) else None
    if o.action in ("voice", "file"):
        try:
            return _send_media(o, tag)
        except FileNotFoundError:
            raise RuntimeError("این فایل دیگر روی سرور نیست") from None
    if acc.kind == "ig":
        idem = _idem(o)
        if o.action == "private_reply":
            zernio.private_reply(o.comment_id, o.text, idem, x.get("buttons"))
        elif o.action == "public_reply":
            zernio.public_reply(o.comment_id, o.text, idem)
        else:
            zernio.send_dm(acc.external_id, c.conversation_id, o.text, x.get("buttons"), x.get("attachment"), tag, idem)
    elif acc.kind == "wa":
        text = o.text
        if x.get("buttons"):
            text += "\n" + "\n".join(f"{i + 1}) {b['title']}" + (f" — {b['url']}" if b.get("url") else "")
                                     for i, b in enumerate(x["buttons"]))
        if x.get("attachment"):
            text += "\n" + x["attachment"]
        _wa_sent(o, whatsapp.send(c.external_id, text))
    else:
        telegram.send(acc, c.external_id, o.text, x.get("buttons"))


def _typing_now(c):
    """Blue ticks + «typing…» while the model is writing."""
    try:
        if c.account.kind == "wa":
            if c.state.get("last_wa_msg"):
                whatsapp.read(c.external_id, c.state["last_wa_msg"])
            whatsapp.typing(c.external_id, 15000)
        elif c.account.kind == "tg":
            telegram.typing(c.account, c.external_id)
    except Exception:
        pass  # typing is cosmetic


def _typing(o):
    c, acc = o.contact, o.contact.account
    try:
        if acc.kind == "ig" and o.action == "dm" and c.conversation_id:
            zernio.mark_read(c.conversation_id)
            zernio.typing(c.conversation_id)
        elif acc.kind == "wa":
            if c.state.get("last_wa_msg"):
                whatsapp.read(c.external_id, c.state["last_wa_msg"])
            whatsapp.typing(c.external_id, max(1000, (o.due_at - timezone.now()).total_seconds() * 1000))
        elif acc.kind == "tg":
            telegram.typing(acc, c.external_id)
    except Exception:
        pass  # typing is cosmetic


def recover_sending():
    """Rows a crash left between «sending» and «sent». Instagram takes an idempotency key, so a resend is safe; the others would duplicate."""
    q = Outbound.objects.filter(status="sending")
    q.filter(contact__account__kind="ig").update(status="pending")
    q.update(status="failed", error="ارسال نیمه‌کاره ماند؛ شاید رسیده باشد، دوباره فرستاده نشد")


@handler("pace", loose=True)
def pace(_p):
    b = Behavior.load()
    now = timezone.now()
    if b.pause_until and b.pause_until <= now:
        b.paused, b.pause_until = False, None
        b.save(update_fields=["paused", "pause_until"])
    if b.paused:   # bot replies wait; the operator's own manual replies still go out
        Outbound.objects.filter(status="pending", manual=False).update(status="held")
    held = [] if b.paused else list(Outbound.objects.filter(status="held").select_related("contact__account").order_by("due_at", "seq"))
    if held:
        pace_of = {k: Behavior.of(k) for k in {o.contact.account.kind for o in held}}
        start = {k: humanize.next_open(now, x) for k, x in pace_of.items()}
        for i, o in enumerate(held):
            x = pace_of[o.contact.account.kind]
            o.due_at = start[o.contact.account.kind] + timedelta(seconds=i * random.uniform(x.gap_min_s, x.gap_max_s) + 5)
            o.typing_at, o.typed, o.status = o.due_at - timedelta(seconds=8), False, "pending"
        Outbound.objects.bulk_update(held, ["due_at", "typing_at", "typed", "status"])
    # expire
    late = list(Outbound.objects.filter(status="pending", deadline__lt=now))
    Outbound.objects.filter(pk__in=[o.pk for o in late], status="pending").update(status="expired", error="زمان مجاز پاسخ گذشت — دستی جواب بده")
    _never_sent(late)
    # typing indicators
    for o in Outbound.objects.select_related("contact__account").filter(
            status="pending", typed=False, typing_at__lte=now, due_at__gt=now)[:3]:   # cosmetic: never let it delay real sends
        _typing(o)
        Outbound.objects.filter(pk=o.pk).update(typed=True)
    backlog.release(b, now, ZERNIO_DAILY_MAX)
    # one person per account per tick; all parts of one answer (text, buttons, voice, comment reply) go out together
    day_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    for acc in Account.objects.filter(active=True):
        _pace_account(acc, now, day_start)


def _pace_account(acc, now, day_start):
    b = Behavior.of(acc.kind)
    if acc.kind != "ig":
        acc.rest_until = None
    resting = acc.rest_until and acc.rest_until > now
    if acc.rest_until and not resting:
        acc.rest_until, acc.sent_since_rest = None, 0
        acc.save(update_fields=["rest_until", "sent_since_rest"])
    if acc.last_send_at and acc.last_send_at + timedelta(seconds=random.uniform(b.gap_min_s, b.gap_max_s)) > now:
        return
    q = Outbound.objects.select_related("contact__account").filter(contact__account=acc, status="pending", due_at__lte=now)
    if resting or b.paused:
        q = q.filter(manual=True)  # resting/paused: only the operator's own manual replies go out
    if acc.kind == "ig":  # Zernio's 10,000/month allowance is per team, so Instagram accounts share one daily ceiling; comment replies are free
        sent = Outbound.objects.filter(status="sent", manual=False, sent_at__gte=day_start, contact__account__kind="ig").exclude(action="public_reply")
        if sent.count() >= min(b.daily_cap, ZERNIO_DAILY_MAX):
            q = q.filter(manual=True)
    o = next((o for o in q.order_by("due_at", "seq")[:20]
              if not Outbound.objects.filter(contact=o.contact, status="pending", run=o.run, seq__lt=o.seq).exists()), None)
    if not o:
        return
    rest = [] if o.manual else list(Outbound.objects.select_related("contact__account").filter(
        contact=o.contact, run=o.run, status="pending", manual=False, seq__gt=o.seq).order_by("seq"))
    done = 0
    for x in [o, *rest]:
        # claimed and committed before the request: a crash cannot send it twice, and a cancel by the operator still wins
        if not Outbound.objects.filter(pk=x.pk, status="pending").update(status="sending"):
            continue
        try:
            _send(x)
        except Retry as r:   # the rest keeps its order and follows this one
            x.status, x.due_at = "pending", now + timedelta(seconds=r.seconds)
            x.save(update_fields=["status", "due_at"])
            break
        except Exception as e:
            x.status, x.error = "failed", redact(e)[:500]
            x.save(update_fields=["status", "error"])
            _never_sent([x])
            if x.action == "private_reply":
                _dm_refused(x, rest)
            continue
        x.status, x.sent_at = "sent", timezone.now()
        x.save(update_fields=["status", "sent_at"])
        if x.run_id and x.seq == 0:
            Run.objects.filter(pk=x.run_id).update(status="sent")
        done += 1
    if not done:
        return
    acc.last_send_at = timezone.now()
    if not o.manual:
        acc.sent_since_rest += 1   # one answer, however many parts it has
        if acc.sent_since_rest >= b.burst_size:
            acc.rest_until = now + timedelta(minutes=random.uniform(b.rest_min_m, b.rest_max_m))
    acc.save(update_fields=["last_send_at", "sent_since_rest", "rest_until"])


def clean_tmp(max_age_s=6 * 3600):
    """Leftovers of crashed uploads/conversions: only our own names (tmp* in the temp dir, *.part/*.tmp in media), older than 6 h."""
    import tempfile
    import time
    cut, n = time.time() - max_age_s, 0
    for d, ok in ((tempfile.gettempdir(), lambda f: f.startswith("tmp")), (settings.MEDIA_ROOT, lambda f: f.endswith((".part", ".tmp")))):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for f in names:
            p = os.path.join(d, f)
            try:
                if ok(f) and os.path.isfile(p) and not os.path.islink(p) and os.path.getmtime(p) < cut:
                    os.remove(p); n += 1
            except OSError:
                pass
    return n


def retention(now=None):
    """RETENTION_DAYS (env, 0 = keep forever): older conversation data is deleted. Contacts, campaigns and Run rows stay,
    so nobody gets a campaign twice and CRM stage/notes survive; only message texts and finished send records go."""
    days = int(os.environ.get("RETENTION_DAYS", "0") or 0)
    if days <= 0:
        return 0
    from inbox.models import WaMsg
    cut = (now or timezone.now()) - timedelta(days=days)
    n = Inbound.objects.filter(created__lt=cut, processed=True).delete()[0]
    n += Outbound.objects.filter(created__lt=cut, status__in=("sent", "failed", "expired", "cancelled")).delete()[0]
    n += WaMsg.objects.filter(at__lt=cut).delete()[0]
    return n


@handler("sync", loose=True)
def sync(_p):
    from automation.models import SeenEvent
    SeenEvent.objects.filter(created__lt=timezone.now() - timedelta(days=7)).delete()
    from core.models import SecurityEvent
    SecurityEvent.objects.filter(at__lt=timezone.now() - timedelta(days=90)).delete()
    retention()
    from publishing import service
    service.poll(zernio.get_post, timezone.now())
    service.sweep(timezone.now())
    clean_tmp()
    from core import health
    health.watch()
    try:
        zernio.reconcile(0)
    except Exception:  # noqa: BLE001  no key / offline: leave the flags as they are
        pass
