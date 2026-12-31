"""Settings -> Connections: every provider failure ends in a message, never a 500 or a half-connected account."""
from unittest import mock
import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from channels_.models import Account
from core.models import Setting

TOKEN = "123456:ABCDEFGHIJKLMNOPQRSTUVWX"


def tg(**answers):
    def post(url, **kw):
        a = answers[url.rsplit("/", 1)[1]]
        if isinstance(a, Exception):
            raise a
        return mock.Mock(json=lambda: a)
    return mock.patch("channels_.telegram.requests.post", side_effect=post)


ME = {"ok": True, "result": {"id": 7, "username": "shop_bot"}}


class Connections(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser("a", "", "p")
        self.client.login(username="a", password="p")

    def connect(self, **answers):
        with tg(**answers), mock.patch("channels_.whatsapp.status", return_value={"status": "offline"}):
            r = self.client.post("/accounts/", {"tg_token": TOKEN}, follow=True)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_telegram_unreachable_is_a_message(self):
        self.assertIn("تلگرام پاسخ نداد", self.connect(getMe=requests.ConnectionError()))
        self.assertFalse(Account.objects.exists())

    def test_wrong_token_is_explained_in_persian(self):
        self.assertIn("توکن ربات درست نیست", self.connect(getMe={"ok": False, "error_code": 401, "description": "Unauthorized"}))

    def test_refused_webhook_leaves_nothing_and_retry_works(self):
        for bad in ({"ok": False, "error_code": 400, "description": "bad webhook"}, requests.ConnectionError()):
            self.connect(getMe=ME, setWebhook=bad)
            self.assertFalse(Account.objects.exists())
        self.assertIn("ربات تلگرام متصل شد", self.connect(getMe=ME, setWebhook={"ok": True, "result": True}))
        acc = Account.objects.get(kind="tg")
        self.assertTrue(Setting.get(f"tg_hook_{acc.pk}"))

    def test_rejected_instagram_key_is_named_as_a_server_problem(self):
        r = mock.Mock(status_code=401, content=b"x", text="x", headers={}, json=lambda: {"error": "Missing API key", "code": "missing"})
        with self.settings(ZERNIO_API_KEY="k" * 20), mock.patch("channels_.zernio.requests.request", return_value=r):
            html = self.client.get("/accounts/connect/instagram/").content.decode()
        self.assertIn("روی سرور معتبر نیست", html)


class ZernioV2Signature(TestCase):
    KEY = b"0123456789abcdef0123456789abcdef"

    def post(self, body=b'{"id":"evt_1","type":"message.received","data":{}}', key=KEY, age=0, sent=None):
        import base64, hashlib, hmac, time
        ts = str(int(time.time()) - age)
        sig = base64.b64encode(hmac.new(key, b"evt_1." + ts.encode() + b"." + body, hashlib.sha256).digest()).decode()
        return self.client.post("/hooks/zernio/", sent or body, content_type="application/json", HTTP_WEBHOOK_ID="evt_1",
                                HTTP_WEBHOOK_TIMESTAMP=ts, HTTP_WEBHOOK_SIGNATURE=f"v1,AAAA v1,{sig}").status_code

    def test_v2_signature(self):
        import base64
        Setting.put("zernio_webhook_secret", "whsec_" + base64.b64encode(self.KEY).decode(), secret=True)
        self.assertEqual(self.post(), 200)
        self.assertEqual(self.post(key=b"wrong"), 400)
        self.assertEqual(self.post(age=900), 400)
        self.assertEqual(self.post(sent=b'{"id":"evt_2"}'), 400)


class CommentCampaign(TestCase):
    """Real v2 payload shape: the account id is only in data.account.id."""
    CID = "acc1:p1:c1"

    def run_comment(self, follower, buttons):
        from automation.handlers import on_event
        from automation.models import Outbound, Rule
        self.acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)
        Rule.objects.create(name="r", account=self.acc, trigger="comment", keywords=["آرایشگر"], media_id="p1", messages=["سلام"],
                            public_replies=["دایرکت"], buttons=buttons, active=True)
        with mock.patch("channels_.zernio.is_follower", return_value=follower):
            on_event({"src": "zernio", "ev": {"id": "e1", "type": "comment.received", "data": {
                "account": {"id": "acc1"}, "post": {"id": None, "platformPostId": "p1"},
                "object": {"id": self.CID, "message": "آرایشگر", "from": {"id": "u1", "username": "x", "isOwner": False}}}}})
            self.think_all()
        self.assertEqual(Outbound.objects.get(action="public_reply").comment_id, self.CID)
        return Outbound.objects.get(action="private_reply")

    def think_all(self):
        from automation.handlers import think
        from jobs.models import Job
        for j in Job.objects.filter(kind="think", status="queued"):
            think(j.payload)
            j.delete()

    def dms_after_writing_back(self, n):
        from automation.handlers import on_event
        from automation.models import Outbound
        on_event({"src": "zernio", "ev": {"id": f"m{n}", "type": "message.received", "data": {"account": {"id": "acc1"}, "object": {
            "id": f"m{n}", "accountId": "acc1", "conversationId": "v1", "senderId": "u1", "message": "لینک", "direction": "incoming"}}}})
        self.think_all()
        return list(Outbound.objects.filter(action="dm"))

    URL = [{"title": "فرم", "url": "https://example.com"}]

    def test_follower_gets_text_and_buttons_in_one_message(self):
        from automation.handlers import _send
        o = self.run_comment(True, self.URL)
        self.assertEqual((o.text, o.extra["buttons"]), ("سلام", self.URL))
        with mock.patch("channels_.zernio.call") as call:
            _send(o)
        self.assertEqual(call.call_args.kwargs["json"], {"text": "سلام", "buttons": [{"type": "url", **self.URL[0]}]})
        self.assertEqual(self.dms_after_writing_back(1), [])

    def test_everybody_gets_real_buttons(self):
        from automation.models import Outbound
        for state in (False, None):
            with self.subTest(state=state):
                Account.objects.all().delete()
                Outbound.objects.all().delete()
                o = self.run_comment(state, self.URL)
                self.assertEqual((o.text, o.extra["buttons"]), ("سلام", self.URL))

    def test_step_buttons_are_sent_with_the_text_too(self):
        o = self.run_comment(None, [{"title": "قیمت", "payload": "قیمت"}])
        self.assertEqual(o.extra["buttons"][0]["title"], "قیمت")
        self.assertEqual(self.dms_after_writing_back(1), [])

    def test_refused_dm_becomes_an_invitation_under_the_comment(self):
        import datetime as dt
        from django.utils import timezone
        from automation.handlers import pace
        from automation.models import Outbound, Rule, Run
        from channels_.zernio import ZernioError
        from core.models import Behavior
        cache.clear()
        Behavior.load()
        Behavior.objects.update(work_start=dt.time(0, 0), work_end=dt.time(23, 59, 59))
        self.run_comment(None, self.URL)
        Rule.objects.update(also=["dm"])
        Outbound.objects.update(due_at=timezone.now(), typed=True)

        def call(m, path, **k):
            if path.endswith("private-replies"):
                raise ZernioError("not eligible")
            return {}
        with mock.patch("channels_.zernio.call", side_effect=call):
            pace({})
        self.assertEqual(Outbound.objects.get(action="private_reply").status, "failed")
        pub = Outbound.objects.get(action="public_reply")
        self.assertEqual(pub.status, "sent")
        self.assertIn("«آرایشگر»", pub.text)
        self.assertEqual(Run.objects.get().status, "failed")      # so the keyword in a DM still brings the campaign


class OneCampaignForAll(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser("a", "", "p")
        self.client.login(username="a", password="p")
        self.acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)
        self.data = {"name": "n", "account": self.acc.pk, "ctype": ["post", "story", "direct"], "trigger": "comment", "media_id": "p1",
                     "keywords_t": "قیمت", "messages_t": "سلام", "active": "on"}

    def test_edit_keeps_one_campaign_bound_to_its_post(self):
        from automation import engine
        from automation.models import Rule
        new = f"/rules/new/?type=post&account={self.acc.pk}&media_id=p1"
        self.assertEqual(self.client.post(new, self.data).status_code, 302)
        r = Rule.objects.get()
        self.assertEqual(r.triggers(), ["comment", "story_reply", "dm"])
        for kind, media in (("comment", "p1"), ("story_reply", ""), ("dm", ""), ("welcome", "")):
            self.assertEqual(engine.pick([r], kind, "قیمت؟", media), r, kind)
        self.assertIsNone(engine.pick([r], "comment", "قیمت", "p2"))
        html = self.client.get(f"/rules/{r.pk}/").content.decode()
        self.assertEqual(html.count('name="ctype" value="post" checked') + html.count('name="ctype" value="story" checked')
                         + html.count('name="ctype" value="direct" checked'), 3)
        self.client.post(f"/rules/{r.pk}/", {**self.data, "name": "edited"})
        r = Rule.objects.get()
        self.assertEqual((r.name, r.media_id, len(r.triggers())), ("edited", "p1", 3))
        self.assertRedirects(self.client.get(new), f"/rules/{r.pk}/")
        for t in ("post", "story", "direct"):
            self.assertIn(f'id="r{r.pk}"', self.client.get(f"/rules/?type={t}").content.decode())

    def test_direct_with_others_needs_a_keyword(self):
        from automation.models import Rule
        self.assertEqual(self.client.post("/rules/new/", {**self.data, "keywords_t": ""}).status_code, 200)
        self.assertFalse(Rule.objects.exists())

    def test_ai_instruction_is_never_cut(self):
        from automation import ai
        text = "دستور " * 5000 + "پایان"
        self.client.post("/whatsapp/", {"save": "mode", "mode": "ai", "prompt": text})
        self.assertEqual(Setting.get("ai_wa_prompt"), text)
        self.assertNotIn("maxlength=\"4000\"", self.client.get("/whatsapp/").content.decode())
        with mock.patch("core.llm.chat", return_value="ok") as chat:
            ai.reply("wa", "سلام")
        self.assertIn(text, chat.call_args.args[0])


class BacklogRelease(TestCase):
    def test_new_first_then_dm_then_public_invite(self):
        import datetime as dt
        from datetime import timedelta
        from django.utils import timezone
        from automation import backlog
        from automation.models import Backlog, Contact, Outbound, Rule, Run
        from core.models import Behavior
        cache.clear()
        b = Behavior.load()
        b.work_start, b.work_end = dt.time(0, 0), dt.time(23, 59, 59)
        now = timezone.now()
        acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)
        r = Rule.objects.create(name="r", account=acc, trigger="comment", also=["dm"], keywords=["قیمت"], media_id="p1", messages=["سلام"], active=True)
        for u, days in (("old", 12), ("fresh", 1), ("urgent", 6), ("answered", 2)):
            Backlog.objects.create(rule=r, user_id=u, comment_id=f"c-{u}", commented_at=now - timedelta(days=days))
        Outbound.objects.create(contact=Contact.objects.create(account=acc, external_id="answered"), text="x", due_at=now, status="sent")
        waiting = Outbound.objects.create(contact=Contact.objects.create(account=acc, external_id="new"), text="x", due_at=now)

        def step():
            before = set(Outbound.objects.values_list("pk", flat=True))
            backlog.release(b, now, 330)
            o = Outbound.objects.exclude(pk__in=before).first()
            return o and (o.contact.external_id, o.action)
        self.assertIsNone(step())                                   # somebody new is waiting
        Outbound.objects.filter(pk=waiting.pk).update(status="sent")
        self.assertEqual(step(), ("urgent", "private_reply"))
        Outbound.objects.update(status="sent")
        self.assertIsNone(step())                                   # pause between two
        seen = []
        for _ in range(3):
            cache.clear()
            seen.append(step())
            Outbound.objects.update(status="sent")
        self.assertEqual(seen, [("fresh", "private_reply"), ("old", "public_reply"), None])
        self.assertEqual(Backlog.objects.get(user_id="answered").status, "skipped")
        self.assertEqual(set(Run.objects.values_list("contact__external_id", flat=True)), {"urgent", "fresh"})
        self.assertIn("قیمت", Outbound.objects.get(comment_id="c-old").text)


class WholeCampaignAtOnce(TestCase):
    URL = [{"title": "فرم", "url": "https://example.com"}]

    def setUp(self):
        import datetime as dt
        from automation.models import Contact, Rule
        from core.models import Behavior
        from django.utils import timezone
        cache.clear()
        Behavior.load()
        Behavior.objects.update(work_start=dt.time(0, 0), work_end=dt.time(23, 59, 59))
        self.acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)
        self.rule = Rule.objects.create(name="r", account=self.acc, trigger="comment", also=["dm"], keywords=["قیمت"], messages=["سلام"],
                                        public_replies=["دایرکت"], buttons=self.URL, voice="voice/abc.src", active=True)
        self.c = Contact.objects.create(account=self.acc, external_id="u1", username="x")
        self.now = timezone.now()

    def answer(self, kind, text="قیمت", n=1, comment=""):
        from automation.handlers import pace, think
        from automation.models import Inbound, Outbound
        from django.utils import timezone
        Inbound.objects.create(contact=self.c, kind=kind, text=text, comment_id=comment, external_id=f"i{n}")
        Outbound.objects.all().delete()
        Account.objects.update(last_send_at=None)
        with mock.patch("channels_.zernio.is_follower", return_value=True), mock.patch("channels_.zernio.call") as call:
            think({"contact": self.c.pk})
            Outbound.objects.filter(seq=0).update(due_at=timezone.now(), typed=True)   # only the first is due
            pace({})
        self.c.refresh_from_db()
        self.assertFalse(Outbound.objects.filter(status="pending").exists())
        return [(a.args[1], a.kwargs["json"]) for a in call.call_args_list if "json" in a.kwargs]

    def test_direct(self):
        self.c.conversation_id, self.c.last_inbound = "v1", self.now
        self.c.save()
        text, voice = self.answer("dm")
        self.assertEqual((text[1]["message"], len(text[1]["buttons"])), ("سلام", 1))
        self.assertEqual((voice[1]["attachmentType"], voice[1]["attachmentUrl"].endswith("/media/voice/abc.m4a")), ("audio", True))

    def test_comment_with_open_chat_gets_everything_at_once(self):
        self.c.conversation_id, self.c.last_inbound = "v1", self.now
        self.c.save()
        sent = self.answer("comment", comment="c1")
        self.assertEqual([p.rsplit("/", 1)[1] for p, _ in sent], ["private-replies", "messages", "replies"])

    def test_comment_without_chat_gets_the_voice_when_they_write_back(self):
        sent = self.answer("comment", comment="c1")
        self.assertEqual([p.rsplit("/", 1)[1] for p, _ in sent], ["private-replies", "replies"])
        self.assertIn("پیام صوتی", sent[0][1]["text"])
        self.c.conversation_id, self.c.last_inbound = "v1", self.now
        self.c.save()
        back = self.answer("dm", "سلام", 2)
        self.assertEqual([j.get("attachmentType") for _, j in back], ["audio"])
        self.assertNotIn("voice_rule", self.c.state)


class Bell(TestCase):
    def test_wording_link_and_seen(self):
        from automation.handlers import _handoff
        from automation.models import Contact
        from core.models import Notice
        cache.clear()
        User.objects.create_superuser("a", "", "p")
        self.client.login(username="a", password="p")
        wa = Account.objects.create(kind="wa", external_id="w", username="98912")
        c = Contact.objects.create(account=wa, external_id="98935@s.whatsapp.net", name=".", phone="+98935")
        _handoff(c, "سلام")
        n = Notice.objects.get()
        self.assertEqual((n.title, n.url), ("پیام بی‌پاسخ واتس‌اپ از +98935", f"/whatsapp/chat/{c.pk}/"))
        self.assertIn(f'data-id="{n.pk}"', self.client.get("/behavior/").content.decode())
        later = Notice.objects.create(title="تازه")
        self.assertEqual(self.client.post("/notices/read/", {"ids": str(n.pk)}).status_code, 204)
        html = self.client.get("/behavior/").content.decode()
        self.assertNotIn(n.title, html)
        self.assertIn(f'data-id="{later.pk}"', html)
        Notice.objects.filter(pk=n.pk).update(read=False)
        with mock.patch("channels_.whatsapp.status", return_value={"status": "open"}):
            self.assertEqual(self.client.get(n.url).status_code, 200)
        n.refresh_from_db()
        self.assertTrue(n.read)


class ChatSpeed(TestCase):
    def test_whatsapp_is_fast_and_ignores_instagram_settings(self):
        import datetime as dt
        from datetime import timedelta
        from django.utils import timezone
        from automation.handlers import on_event, pace, think
        from automation.models import Outbound
        from core.models import Behavior
        from jobs.models import Job
        cache.clear()
        Behavior.load()
        t = timezone.localtime()
        closed = (t + timedelta(hours=2)).time().replace(microsecond=0)
        Behavior.objects.update(debounce_s=300, delay_min_s=600, delay_max_s=900, gap_min_s=600, gap_max_s=900, burst_size=1, rest_min_m=60, rest_max_m=60,
                                work_start=closed, work_end=(dt.datetime.combine(t.date(), closed) + timedelta(minutes=1)).time())
        acc = Account.objects.create(kind="wa", external_id="w", username="98912", active=True, rest_until=timezone.now() + timedelta(hours=1))
        Setting.put("mode_wa", "ai")
        sent = []
        with mock.patch("channels_.whatsapp._req", side_effect=lambda m, p, **k: sent.append(p) or {}), \
                mock.patch("core.llm.chat", return_value="پاسخ " * 300) as chat:
            for n in range(3):
                on_event({"src": "wa", "ev": {"id": f"m{n}", "jid": f"9893{n}@s.whatsapp.net", "text": "سلام"}})
                job = Job.objects.get(kind="think", status="queued")
                self.assertLess((job.run_at - timezone.now()).total_seconds(), 4)
                think(job.payload)
                job.delete()
                from jobs.worker import run_once
                run_once(["ai"])
                self.assertTrue(Job.objects.filter(kind="pace", run_at__lte=timezone.now()).exists())
                Account.objects.update(last_send_at=timezone.now() - timedelta(seconds=2))
                pace({})
        self.assertEqual(sent.count("/send"), 3)
        self.assertEqual(sent[:2].count("/typing"), 1)
        self.assertFalse(Outbound.objects.exclude(status="sent").exists())
        self.assertGreater(len(Outbound.objects.first().text), 1000)
        self.assertRegex(chat.call_args.args[0], r"ساعت \d\d:\d\d است")
        self.assertEqual(Behavior.load().debounce_s, 300)            # the chat copy never leaks into Instagram's settings
        self.assertEqual(Behavior.of("ig").delay_min_s, 600)

    def test_speed_fields_are_per_channel(self):
        from core.models import Behavior
        User.objects.create_superuser("a", "", "p")
        self.client.login(username="a", password="p")
        self.client.post("/whatsapp/", {"save": "mode", "mode": "template", "prompt": "x", "wait": "7", "delay": "9999"})
        self.assertEqual((Behavior.chat_speed("wa"), Behavior.chat_speed("tg")), ((7, 600), (3, 0)))


class AiSearch(TestCase):
    def test_search_sites_citations_and_fallback(self):
        from automation import ai
        Setting.put("llm_url", "http://x/v1"); Setting.put("llm_model", "m")
        Setting.put("ai_wa_search", "canada.ca uscis.gov")
        cited = "حداقل **۱۷٫۹۵ دلار** است. ([canada.ca](https://www.canada.ca/a?b=1), [b](https://b.ca)) فرم: https://your-site.example/form/"
        seen = []

        def post(url, json=None, **k):
            seen.append(json)
            if "tools" in json and len(seen) == 2:
                return mock.Mock(raise_for_status=mock.Mock(side_effect=requests.HTTPError(response=mock.Mock(status_code=400))))
            return mock.Mock(text="{}", json=lambda: {"choices": [{"message": {"content": cited}}]})
        with mock.patch("core.llm.requests.post", side_effect=post):
            self.assertEqual(ai.reply("wa", "؟"), "حداقل *۱۷٫۹۵ دلار* است. فرم: https://your-site.example/form/")
            ai.reply("wa", "؟")
            ai.reply("tg", "؟")
        self.assertEqual(seen[0]["tools"][0]["filters"]["allowed_domains"], ["canada.ca", "uscis.gov"])
        self.assertEqual(["tools" in j for j in seen], [True, True, False, False])
        self.assertIn(ai.NO_SEARCH, seen[2]["messages"][0]["content"])
        self.assertNotIn(ai.NO_SEARCH, seen[0]["messages"][0]["content"])


class InstagramMirror(TestCase):
    def ev(self, n, direction, text, via=None, typ=None, **obj):
        o = {"id": f"mid{n}", "accountId": "acc1", "conversationId": "cv1", "message": text, "direction": direction, "sentVia": via, "attachments": [],
             "senderId": "u1" if direction == "incoming" else "me", "createdAt": f"2026-12-30T10:0{n}:00.000Z", **obj}
        return {"src": "zernio", "ev": {"id": f"e{n}", "type": "message.received" if direction == "incoming" else "message.sent", "data": {
            "object": o, "account": {"id": "acc1"}, "conversation": {"id": "cv1", "participantId": "u1"},
            "sender": {"name": "علی", "username": "ali"} if direction == "incoming" else {"username": "shop"},
            "metadata": {"metaInteractive": {"buttons": [{"title": "فرم"}]}} if via else {}}}}

    def setUp(self):
        cache.clear()
        User.objects.create_superuser("a", "", "p")
        self.client.login(username="a", password="p")
        self.acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)

    def test_every_direction_is_shown_once(self):
        from automation.handlers import on_event
        from automation.models import Contact
        from inbox.models import WaMsg
        for e in (self.ev(1, "outgoing", "متن کمپین", "api"), self.ev(2, "incoming", "سلام"), self.ev(3, "outgoing", "جواب همکار"), self.ev(2, "incoming", "سلام")):
            on_event(e)
        c = Contact.objects.get()
        self.assertEqual((c.external_id, c.username, c.conversation_id), ("u1", "ali", "cv1"))
        self.assertEqual(list(WaMsg.objects.values_list("mine", "via")), [(True, "bot"), (False, ""), (True, "phone")])
        self.assertEqual(self.client.get("/inbox/unread/").json()["g"]["ig_dm"], 1)
        self.assertEqual(self.client.get("/inbox/unread/").json()["g"]["wa_dm"], 0)
        html = self.client.get(f"/inbox/ig/dm/{c.pk}/").content.decode()
        for t in ("متن کمپین", "🔘 فرم", "سلام", "جواب همکار", "از گوشی", "شما: جواب همکار"):
            self.assertIn(t, html)

    def test_history_import_and_paging(self):
        from automation.models import Contact
        from inbox import ig
        from inbox.models import WaMsg
        convs = [{"id": f"cv{i}", "participantId": f"p{i}", "participantUsername": f"user{i}", "updatedTime": "2026-12-29T10:00:00.000Z"} for i in range(160)]

        def pages(path, most=400, **k):
            if path == "/conversations":
                return iter(convs)
            i = path.split("/")[2]
            return iter([{"id": f"{i}-1", "message": "پیام", "direction": "incoming" if i == "cv7" else "outgoing", "createdAt": "2026-12-29T10:00:00.000Z"}])
        with mock.patch("channels_.zernio.pages", side_effect=pages), mock.patch("inbox.ig.time.sleep"):
            self.assertEqual(ig.sync(self.acc, full=True), (160, 1))
            self.assertEqual(ig.sync(self.acc), (0, 0))        # nothing new: no message is fetched again
        self.assertEqual((Contact.objects.count(), WaMsg.objects.count()), (160, 160))
        self.assertEqual(self.client.get("/inbox/unread/").json()["g"]["ig_dm"], 1)
        html = self.client.get("/inbox/ig/dm/").content.decode()
        self.assertEqual(html.count('class="ix-item'), 150)
        self.assertIn("?n=300", html)
        html = self.client.get("/inbox/ig/dm/?n=300").content.decode()
        self.assertEqual(html.count('class="ix-item'), 160)
        self.assertNotIn("گفتگوهای قدیمی‌تر", html)


class Reminder(TestCase):
    def test_only_the_bare_keyword_is_reminded(self):
        from automation.handlers import think
        from automation.models import Contact, Inbound, Outbound, Rule
        from django.utils import timezone
        cache.clear()
        acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)
        c = Contact.objects.create(account=acc, external_id="u", conversation_id="v", last_inbound=timezone.now())
        Rule.objects.create(name="r", account=acc, trigger="dm", also=["comment"], keywords=["آرایشگر", "فرصت شغلی"], messages=["متن"], reminders=["یادآوری"], active=True)

        def say(n, text, kind="dm"):
            Inbound.objects.create(contact=c, kind=kind, text=text, comment_id="c" if kind == "comment" else "", external_id=f"i{n}")
            think({"contact": c.pk})
            c.refresh_from_db()
            return list(Outbound.objects.order_by("id").values_list("text", flat=True))
        self.assertEqual(say(1, "آرایشگر"), ["متن"])
        for n, t in enumerate(("سلام من آرایشگر هستم", "ممنون", "آرایشگر ۲۴ سال سابقه", "آرایشگری"), 2):
            self.assertEqual(say(n, t), ["متن"], t)
        self.assertEqual(say(8, "من آرایشگر هستم", "comment"), ["متن"])
        self.assertEqual(say(9, " آرایشگر!! 🌹"), ["متن", "یادآوری"])
        self.assertEqual(say(10, "آرایشگر"), ["متن", "یادآوری"])      # once


class Audit(TestCase):
    """Findings of the full review: each of these failed before its fix."""
    def setUp(self):
        cache.clear()
        self.root = User.objects.create_superuser("a", "", "p")
        self.client.login(username="a", password="p")
        self.wa = Account.objects.create(kind="wa", external_id="w", username="98912", active=True)
        self.ig = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)

    def contact(self, acc, ext="u1", **kw):
        from django.utils import timezone
        from automation.models import Contact
        return Contact.objects.create(account=acc, external_id=ext, conversation_id="v", last_inbound=timezone.now(), **kw)

    def out(self, c, **kw):
        from django.utils import timezone
        from automation.models import Outbound
        return Outbound.objects.create(contact=c, due_at=timezone.now(), typed=True, **{"text": "x", **kw})

    def test_nul_in_a_whatsapp_message_does_not_block_the_line(self):
        from jobs.models import Job
        with mock.patch.dict("os.environ", {"WA_SECRET": "s"}):
            r = self.client.post("/hooks/wa/", data='{"t":"batch","items":[{"t":"msg","id":"1","text":"a\\u0000b\\ud800"}]}', content_type="application/json", headers={"X-WA-Secret": "s"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Job.objects.get(kind="wamirror").payload["items"][0]["text"], "ab")

    def test_event_is_not_lost_when_the_queue_write_fails(self):
        from jobs.models import Job
        body = dict(data='{"id":"e1"}', content_type="application/json", headers={"X-WA-Secret": "s"})
        self.client.raise_request_exception = False
        with mock.patch.dict("os.environ", {"WA_SECRET": "s"}):
            with mock.patch("channels_.views.enqueue", side_effect=RuntimeError):
                self.assertEqual(self.client.post("/hooks/wa/", **body).status_code, 500)
            self.assertEqual(self.client.post("/hooks/wa/", **body).content, b"ok")
            self.assertEqual(self.client.post("/hooks/wa/", **body).content, b"dup")
        self.assertEqual(Job.objects.filter(kind="event").count(), 1)

    def test_crash_during_a_send_never_duplicates_a_chat_message(self):
        from automation.handlers import pace, recover_sending
        w, i = self.out(self.contact(self.wa)), self.out(self.contact(self.ig))
        type(w).objects.update(status="sending")
        recover_sending()
        w.refresh_from_db(); i.refresh_from_db()
        self.assertEqual((w.status, i.status), ("failed", "pending"))      # Instagram has an idempotency key
        with mock.patch("channels_.whatsapp.send") as send, mock.patch("channels_.zernio.call", return_value={}):
            pace({})
        send.assert_not_called()

    def test_message_is_claimed_before_it_is_sent(self):
        from automation.handlers import pace
        o = self.out(self.contact(self.wa))
        seen = []
        with mock.patch("channels_.whatsapp.send", side_effect=lambda *a: seen.append(type(o).objects.get().status) or {}):
            pace({}); pace({})
        self.assertEqual(seen, ["sending"])

    def test_broken_connection_after_send_is_not_retried(self):
        from urllib3.exceptions import ProtocolError
        from channels_ import telegram, whatsapp
        from jobs.worker import Retry
        for exc, want in ((requests.ConnectionError(ProtocolError("reset")), RuntimeError), (requests.ConnectionError("refused"), Retry)):
            with mock.patch("requests.request", side_effect=exc), self.assertRaises(want):
                whatsapp.send("1", "x")
            with mock.patch("requests.post", side_effect=exc), self.assertRaises(want):
                telegram.api("t", "sendMessage")

    def test_expired_campaign_can_be_asked_for_again(self):
        from datetime import timedelta
        from django.utils import timezone
        from automation.handlers import pace
        from automation.models import Rule, Run
        c = self.contact(self.ig)
        run = Run.objects.create(rule=Rule.objects.create(name="r", account=self.ig, keywords=["k"], messages=["m"]), contact=c, event_id="1")
        self.out(c, run=run, deadline=timezone.now() - timedelta(minutes=1))
        pace({})
        run.refresh_from_db()
        self.assertEqual(run.status, "failed")

    def test_operator_answer_wins_over_a_slow_model(self):
        from automation.handlers import ai_answer
        from automation.models import Outbound
        from core.models import Notice
        c = self.contact(self.wa)
        with mock.patch("automation.ai.reply", side_effect=lambda *a: self.out(c, manual=True, text="همکار") and "ربات"), mock.patch("automation.handlers._typing_now"):
            ai_answer({"contact": c.pk, "text": "؟"})
        self.assertEqual([o.text for o in Outbound.objects.all()], ["همکار"])
        with mock.patch("automation.ai.reply", side_effect=RuntimeError), mock.patch("automation.handlers._typing_now"):
            ai_answer({"contact": c.pk, "text": "؟"}); ai_answer({"contact": c.pk, "text": "؟"})
        self.assertEqual(Notice.objects.count(), 1)

    def test_throttled_provider_does_not_hold_the_worker(self):
        from inbox import ig
        from jobs.worker import Retry
        Setting.put("zernio_key", "k", secret=True)
        with mock.patch("channels_.zernio.call", side_effect=Retry(600)), mock.patch("time.sleep") as nap:
            ig.igsync({})
        nap.assert_not_called()

    def test_ai_limit_survives_a_pause(self):
        from automation import handlers
        c = self.contact(self.wa)
        with mock.patch.object(cache, "set", wraps=cache.set) as st:
            handlers._ai_budget(c)
        self.assertEqual(st.call_args.args[2], 86400)

    def test_throttled_posts_page_says_so_and_retries(self):
        from jobs.worker import Retry
        with mock.patch("channels_.zernio.content", side_effect=Retry(11)):
            j = self.client.get(reverse("rule_posts_data", args=[self.ig.pk])).json()
        self.assertEqual(j["retry"], 11)
        self.assertNotIn("11", j["error"])

    def test_post_that_could_not_be_cancelled_stays(self):
        from django.utils import timezone
        from channels_.zernio import ZernioError
        from jobs.worker import Retry
        from publishing.models import ScheduledPost
        sp = ScheduledPost.objects.create(type="post", media=[], due_at=timezone.now(), zernio_post_id="z")
        url = reverse("post_delete", args=[sp.pk])
        with mock.patch("channels_.zernio.delete_post", side_effect=Retry(5)):
            self.client.post(url)
        self.assertTrue(ScheduledPost.objects.exists())
        with mock.patch("channels_.zernio.delete_post", side_effect=ZernioError("gone", "", 404)):
            self.client.post(url)
        self.assertFalse(ScheduledPost.objects.exists())

    def test_delayed_post_submit(self):
        from datetime import timedelta
        from django.utils import timezone
        from publishing import service
        from publishing.models import ScheduledPost
        sp = ScheduledPost.objects.create(type="post", media=["/media/a.jpg"], due_at=timezone.now() + timedelta(hours=2))
        with mock.patch("channels_.zernio.create_post", return_value={"data": {"id": "z9"}}) as cp:
            service.submit_later({"id": sp.pk}); service.submit_later({"id": sp.pk})
        sp.refresh_from_db()
        self.assertEqual((cp.call_count, sp.zernio_post_id), (1, "z9"))

    def test_same_reply_twice_is_one_message(self):
        from automation.models import Outbound
        c = self.contact(self.ig)
        for _ in range(3):
            self.client.post(f"/inbox/ig/dm/{c.pk}/", {"act": "reply", "text": "سلام"})
        self.assertEqual(Outbound.objects.count(), 1)

    def test_sent_message_cannot_be_queued_again(self):
        o = self.out(self.contact(self.ig), status="sent")
        self.client.post(reverse("queue_op", args=[o.pk, "now"]))
        o.refresh_from_db()
        self.assertEqual(o.status, "sent")

    def test_last_admin_and_unseen_notices(self):
        from core.models import Notice
        User.objects.create_user("b", password="p")
        self.client.post("/settings/?tab=admins", {"act": "admin_del", "pk": f"0{self.root.pk}"})
        self.assertTrue(User.objects.filter(pk=self.root.pk).exists())
        a, b = Notice.objects.create(kind="info", title="old"), Notice.objects.create(kind="info", title="new")
        self.client.post("/notices/read/", {"ids": str(b.pk)})
        a.refresh_from_db()
        self.assertFalse(a.read)

    def test_stranger_cannot_upload(self):
        from django.test import Client
        from django.core.files.uploadedfile import SimpleUploadedFile
        r = Client().post("/posts/new/", {"media": SimpleUploadedFile("a.mp4", b"x" * 1_100_000)})
        self.assertEqual((r.status_code, r.content), (403, b"Login required"))

    def test_hostile_inputs(self):
        from core import portable
        from insights import news
        from django.test import Client
        self.assertFalse(news.safe_url("https://["))
        self.assertIsNone(news._day("2026-02-30"))
        Setting.put("tg_hook_1", "s", secret=True)
        self.assertEqual(Client().post("/hooks/tg/1/", data="{}", content_type="application/json", headers={"X-Telegram-Bot-Api-Secret-Token": "é"}).status_code, 403)
        item = {"name": "n", "trigger": "dm", "account": {"kind": "ig"}, "messages": ["m"], "keywords": ["k"], "voice_m4a": 5}
        r = portable.import_rules({"format": portable.FORMAT, "version": portable.VERSION, "campaigns": [item, {**item, "name": "a\x00"}]})
        self.assertEqual((r["added"], len(r["skipped"])), (1, 1))

    def test_shipped_compose_file_passes_the_updater_policy(self):
        import importlib.util
        import os
        import re
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        spec = importlib.util.spec_from_file_location("upd", os.path.join(here, "deploy", "update.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        txt = open(os.path.join(here, "docker-compose.yml"), encoding="utf-8").read()
        svc = {n: {"cap_add": re.findall(r"\w+", c)} for n, c in re.findall(r"\n  (\w+):\n(?:    .*\n)*?    cap_add: \[(.*?)\]", txt)}
        self.assertEqual(set(svc), {"db", "caddy"})
        self.assertEqual(m.compose_policy({"services": svc}), [])
        self.assertTrue(m.compose_policy({"services": {"web": {"cap_add": ["CHOWN"]}}}))

    def test_quick_second_message_does_not_cancel_the_template(self):
        from automation.handlers import pace, think
        from automation.models import Inbound, Outbound, Rule
        Rule.objects.create(name="w", account=self.wa, trigger="welcome", messages=["خوش آمدید"], active=True)
        c = self.contact(self.wa)
        for n in range(2):
            Inbound.objects.create(contact=c, text=f"پیام {n}", external_id=f"q{n}")
            think({"contact": c.pk})
        c.refresh_from_db()
        self.assertTrue(c.human)
        Outbound.objects.update(due_at=c.last_inbound, typed=True)
        with mock.patch("channels_.whatsapp.send", return_value={}) as send:
            pace({})
        self.assertEqual([x.args[1] for x in send.call_args_list], ["خوش آمدید"])
