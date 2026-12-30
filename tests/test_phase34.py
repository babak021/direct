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
