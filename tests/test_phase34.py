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

    def test_others_get_the_links_as_text_in_the_same_message(self):
        for state in (False, None):
            with self.subTest(state=state):
                Account.objects.all().delete()
                from automation.models import Outbound
                Outbound.objects.all().delete()
                o = self.run_comment(state, self.URL)
                self.assertIn("فرم: https://example.com", o.text)
                self.assertFalse(o.extra.get("buttons"))

    def test_multi_step_buttons_follow_the_first_message_once(self):
        o = self.run_comment(False, [{"title": "قیمت", "payload": "قیمت"}])
        self.assertIn("یک پیام بده", o.text)
        self.assertEqual(self.dms_after_writing_back(1)[0].extra["buttons"][0]["title"], "قیمت")
        self.assertEqual(len(self.dms_after_writing_back(2)), 1)
