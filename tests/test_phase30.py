"""v5.6 audit fixes: each test fails on the old code."""
import json
from datetime import timedelta
from unittest import mock
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from automation import handlers
from automation.models import Contact, Inbound, Outbound
from channels_.models import Account
from core.models import Behavior, Setting
from jobs.models import Job, enqueue
from jobs.worker import HANDLERS, run_once


class WorkerSurvivesBadJob(TestCase):
    def test_db_error_in_handler_does_not_wedge_the_queue(self):
        acc = Account.objects.create(kind="ig", external_id="a1")

        def boom(_p):
            Contact.objects.create(account=acc, external_id="x", name="n" * 500)   # DataError: value too long
        HANDLERS["boom"] = boom
        try:
            j = enqueue("boom", {})
            self.assertTrue(run_once())              # old code: TransactionManagementError escaped here
            j.refresh_from_db()
            self.assertEqual((j.status, j.attempts), ("queued", 1))
            self.assertIn("DataError", j.error)
        finally:
            HANDLERS.pop("boom")

    def test_long_telegram_name_is_cut_not_crashing(self):
        acc = Account.objects.create(kind="tg", external_id="b1")
        handlers.on_event({"src": "tg", "account": acc.id, "ev": {"update_id": 1, "message": {
            "chat": {"id": 5, "type": "private"}, "from": {"first_name": "a" * 64, "last_name": "b" * 64}, "text": "hi"}}})
        self.assertEqual(len(Contact.objects.get(account=acc).name), 120)


class ContactStateNotOverwritten(TestCase):
    def test_on_event_keeps_a_handoff_made_meanwhile(self):
        acc = Account.objects.create(kind="tg", external_id="b2")
        c = Contact.objects.create(account=acc, external_id="7")
        stale = Contact.objects.get(pk=c.pk)
        Contact.objects.filter(pk=c.pk).update(human=True)
        with mock.patch.object(Contact.objects, "get_or_create", return_value=(stale, False)):
            handlers.on_event({"src": "tg", "account": acc.id, "ev": {"update_id": 2, "message": {"chat": {"id": 7, "type": "private"}, "from": {}, "text": "x"}}})
        self.assertTrue(Contact.objects.get(pk=c.pk).human)


class StopWords(TestCase):
    def test_stop_from_opted_out_or_human_contact_sends_nothing(self):
        acc = Account.objects.create(kind="tg", external_id="b3")
        for flags in ({"opted_out": True}, {"human": True}):
            c = Contact.objects.create(account=acc, external_id=str(flags), **flags)
            Inbound.objects.create(contact=c, kind="dm", text="لغو", external_id=f"e{c.pk}")
            handlers.think({"contact": c.pk})
            self.assertFalse(Outbound.objects.filter(contact=c).exists(), flags)


class PausedStillSendsManual(TestCase):
    def test_manual_reply_goes_out_while_paused(self):
        acc = Account.objects.create(kind="tg", external_id="b4")
        c = Contact.objects.create(account=acc, external_id="9")
        b = Behavior.load(); b.paused = True; b.gap_min_s = b.gap_max_s = 0; b.save()
        o = Outbound.objects.create(contact=c, action="dm", text="hi", manual=True, due_at=timezone.now() - timedelta(seconds=1))
        bot = Outbound.objects.create(contact=c, action="dm", text="bot", due_at=timezone.now() - timedelta(seconds=1), seq=1)
        with mock.patch("channels_.telegram.send") as send:
            handlers.pace({})
        o.refresh_from_db(); bot.refresh_from_db()
        self.assertEqual((o.status, bot.status), ("sent", "held"))
        send.assert_called_once()


class AiBudget(TestCase):
    def test_ai_calls_are_capped_per_contact_per_day(self):
        acc = Account.objects.create(kind="wa", external_id="w1")
        c = Contact.objects.create(account=acc, external_id="1@s")
        self.assertTrue(all(handlers._ai_budget(c) for _ in range(handlers.AI_PER_CONTACT_DAY)))
        self.assertFalse(handlers._ai_budget(c))


class SendTimeoutIsNotResent(TestCase):
    def test_read_timeout_on_send_is_a_failure_not_a_retry(self):
        import requests
        from channels_ import telegram, whatsapp
        from jobs.worker import Retry
        with mock.patch("requests.request", side_effect=requests.ReadTimeout):
            with self.assertRaises(RuntimeError):
                whatsapp.send("1@s", "hi")
            with self.assertRaises(Retry):      # read-only call: retry is safe
                whatsapp.status.__wrapped__ if hasattr(whatsapp.status, "__wrapped__") else whatsapp._req("GET", "/status")
        with mock.patch("requests.post", side_effect=requests.ReadTimeout):
            with self.assertRaises(RuntimeError):
                telegram.api("t", "sendMessage", chat_id=1, text="x")


class NoNoneEventKey(TestCase):
    def test_two_id_less_zernio_messages_are_both_kept(self):
        acc = Account.objects.create(kind="ig", external_id="z1")
        for who in ("u1", "u2"):
            handlers.on_event({"src": "zernio", "ev": {"type": "message.received", "data": {"accountId": "z1", "object": {"senderId": who, "message": "hi " + who}}}})
        self.assertEqual(Inbound.objects.count(), 2)


class OneQueuedTimerJob(TestCase):
    def test_restarted_workers_do_not_stack_periodic_jobs(self):
        from jobs.management.commands.runworker import Command
        with mock.patch("jobs.management.commands.runworker.run_once", return_value=False):
            Command().tick(); Command().tick()       # two processes / a restart
        for k in ("sync", "insights", "algo_news", "pace"):
            self.assertEqual(Job.objects.filter(kind=k, status="queued").count(), 1, k)


class Web(TestCase):
    def setUp(self):
        self.root = User.objects.create_superuser("root", password="Root-Pass-123!")
        self.c = Client(); self.c.force_login(self.root)

    def test_open_redirect_is_closed(self):
        for nxt in ("https://evil.example/x", "//evil.example/x", "/\\evil.example"):
            loc = self.c.post("/pause/", {"for": "resume", "next": nxt})["Location"]
            self.assertTrue(loc.startswith("/") and not loc.startswith("//"), loc)
        self.assertEqual(self.c.post("/pause/", {"for": "resume", "next": "/inbox/"})["Location"], "/inbox/")

    def test_hostile_numbers_never_500(self):
        self.assertEqual(self.c.post("/pause/", {"for": "99999999999999"}).status_code, 302)
        self.assertEqual(self.c.post("/pause/", {"for": "\u00b2"}).status_code, 302)
        self.assertLess(self.c.get("/accounts/connect/instagram/?re=\u00b2").status_code, 500)

    def test_typing_speed_zero_is_refused(self):
        from core.views import BehaviorForm
        b = Behavior.load()
        data = {f.name: getattr(b, f.name) for f in Behavior._meta.fields if f.name not in ("id", "paused", "pause_until", "wa_daily_cap")}
        data.update(cps_min=0, cps_max=0, work_start="09:00", work_end="23:00")
        f = BehaviorForm(data, instance=b)
        self.assertFalse(f.is_valid())
        self.assertIn("cps_min", f.errors)

    def test_setup_token_with_non_ascii_is_not_500(self):
        User.objects.all().delete()
        import core.setup as s
        s._done = False
        with override_settings(SETUP_TOKEN="a" * 32):
            self.assertLess(Client().get("/setup/?t=%C3%A9").status_code, 500)

    def test_lockout_is_per_ip_not_global_for_the_username(self):
        bad = Client(REMOTE_ADDR="10.0.0.1")
        for _ in range(6):
            bad.post("/login/", {"username": "root", "password": "wrong"})
        self.assertEqual(bad.post("/login/", {"username": "root", "password": "wrong"}).status_code, 429)
        owner = Client(REMOTE_ADDR="10.0.0.2")
        self.assertEqual(owner.post("/login/", {"username": "root", "password": "Root-Pass-123!"}).status_code, 302)

    def test_analytics_button_sends_a_csrf_token_it_can_read(self):
        Account.objects.create(kind="ig", external_id="ig9", username="p")
        html = self.c.get("/analytics/").content.decode()
        self.assertIn('data-csrf="', html)
        self.assertNotIn("document.cookie.match(/csrftoken", html)

    def test_news_source_resolving_to_private_address_is_refused(self):
        from insights import news
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            self.assertFalse(news.safe_url("https://127.0.0.1.nip.io/", resolve=True))
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
            self.assertTrue(news.safe_url("https://example.com/", resolve=True))

    def test_wa_status_with_unexpected_me_shape_is_not_500(self):
        with mock.patch("channels_.whatsapp.status", return_value={"status": "open", "me": {"id": "x"}}):
            self.assertEqual(self.c.get("/accounts/wa/status/").status_code, 200)

    def test_wa_hook_refuses_when_secret_unset(self):
        import os
        with mock.patch.dict(os.environ, {"WA_SECRET": ""}):
            r = Client().post("/hooks/wa/", json.dumps({"id": "1"}), content_type="application/json", HTTP_X_WA_SECRET="")
        self.assertEqual(r.status_code, 403)
