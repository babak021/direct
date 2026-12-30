"""Settings -> Connections: every provider failure ends in a message, never a 500 or a half-connected account."""
from unittest import mock
import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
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
    def test_comment_is_answered_and_links_follow_the_first_message(self):
        from automation.handlers import on_event, think
        from automation.models import Inbound, Outbound, Rule
        from jobs.models import Job
        acc = Account.objects.create(kind="ig", external_id="acc1", username="shop", active=True)
        Rule.objects.create(name="r", account=acc, trigger="comment", keywords=["آرایشگر"], media_id="p1", messages=["سلام"],
                            public_replies=["دایرکت"], buttons=[{"title": "فرم", "url": "https://example.com"}], active=True)
        cid = "acc1:p1:c1"

        def think_all():
            for j in Job.objects.filter(kind="think", status="queued"):
                think(j.payload)
                j.delete()

        on_event({"src": "zernio", "ev": {"id": "e1", "type": "comment.received", "data": {
            "account": {"id": "acc1"}, "post": {"id": None, "platformPostId": "p1"},
            "object": {"id": cid, "message": "ارایشگر آرایشگر", "from": {"id": "u1", "username": "x", "isOwner": False}}}}})
        self.assertEqual(Inbound.objects.get().comment_id, cid)
        think_all()
        self.assertEqual(sorted(Outbound.objects.values_list("action", "comment_id")), [("private_reply", cid), ("public_reply", cid)])

        def dm(n):
            on_event({"src": "zernio", "ev": {"id": f"m{n}", "type": "message.received", "data": {"account": {"id": "acc1"}, "object": {
                "id": f"m{n}", "accountId": "acc1", "conversationId": "v1", "senderId": "u1", "message": "لینک", "direction": "incoming"}}}})
            think_all()
        dm(1)
        out = Outbound.objects.get(action="dm")
        self.assertEqual(out.extra["buttons"][0]["url"], "https://example.com")
        dm(2)
        self.assertEqual(Outbound.objects.filter(action="dm").count(), 1)
