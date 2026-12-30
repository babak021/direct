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
