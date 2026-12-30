"""P3 product: Zernio rate limits, duplicate publishing, security events, health monitoring, per-install isolation."""
import os
import time
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from core.models import SecurityEvent, Setting
from jobs.worker import Retry

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ZernioRateLimit(TestCase):
    def setUp(self):
        cache.clear(); Setting.put("zernio_key", "k-test-123456", secret=True)

    def resp(self, code, headers=None):
        r = mock.Mock(status_code=code, headers=headers or {}, content=b"{}"); r.json.return_value = {}
        return r

    def test_429_sets_shared_cooldown_and_blocks_further_calls_without_network(self):
        from channels_ import zernio
        with mock.patch("requests.request", return_value=self.resp(429, {"Retry-After": "40"})) as rq:
            with self.assertRaises(Retry) as e:
                zernio.call("GET", "/accounts")
            self.assertEqual(e.exception.seconds, 40)
            with self.assertRaises(Retry) as e2:
                zernio.call("POST", "/messages", json={})
            self.assertTrue(30 <= e2.exception.seconds <= 41)
            self.assertEqual(rq.call_count, 1)                       # the second call never left the server

    def test_bad_or_huge_retry_after_is_bounded(self):
        from channels_ import zernio
        for h, want in (({"Retry-After": "soon"}, 15), ({"Retry-After": "999999"}, 3600), ({}, 15)):
            cache.clear()
            with mock.patch("requests.request", return_value=self.resp(429, h)):
                with self.assertRaises(Retry) as e:
                    zernio.call("GET", "/x")
            self.assertEqual(e.exception.seconds, want, h)

    def test_server_error_and_network_error_retry_without_cooldown(self):
        import requests
        from channels_ import zernio
        with mock.patch("requests.request", return_value=self.resp(502)):
            with self.assertRaises(Retry):
                zernio.call("GET", "/x")
        with mock.patch("requests.request", side_effect=requests.ConnectionError()):
            with self.assertRaises(Retry):
                zernio.call("GET", "/x")
        self.assertIsNone(cache.get(zernio.COOL))


class DuplicatePublish(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser("a", "", "p"); self.client.login(username="a", password="p")

    def test_same_nonce_is_accepted_once(self):
        from publishing.models import ScheduledPost
        with mock.patch("core.views.PostForm") as F:
            F.return_value.is_valid.return_value = False
            F.return_value.data = {}
            r1 = self.client.post("/posts/new/", {"nonce": "n-1", "kind": "post"})
            r2 = self.client.post("/posts/new/", {"nonce": "n-1", "kind": "post"})
        self.assertEqual(F.return_value.is_valid.call_count, 1)        # the replay never reached the form / Zernio
        self.assertEqual(r2.status_code, 302); self.assertEqual(ScheduledPost.objects.count(), 0)
        self.assertNotEqual(r1.status_code, 500)

    def test_form_carries_a_fresh_nonce_and_zernio_idempotency_key(self):
        h1 = self.client.get("/posts/new/").content.decode(); h2 = self.client.get("/posts/new/").content.decode()
        import re
        n1, n2 = (re.search(r'name="nonce" value="([^"]+)"', h).group(1) for h in (h1, h2))
        self.assertNotEqual(n1, n2)
        src = open(os.path.join(HERE, "core", "views.py")).read()
        self.assertIn('zernio.create_post("post-" + _idem(sp)', src)          # Zernio dedupes retries of the same post id


class SecurityEvents(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser("boss", "", "Xk9#long-pass-1"); User.objects.create_user("u", "", "Xk9#long-pass-2")

    def test_login_fail_lockout_ok_and_admin_changes_are_logged(self):
        for _ in range(5):
            self.client.post("/login/", {"username": "boss", "password": "wrong"})
        self.client.post("/login/", {"username": "boss", "password": "wrong"})
        kinds = list(SecurityEvent.objects.values_list("kind", flat=True))
        self.assertEqual(kinds.count("login_fail"), 5); self.assertIn("lockout", kinds)
        cache.clear()
        self.client.post("/login/", {"username": "boss", "password": "Xk9#long-pass-1"})
        self.assertTrue(SecurityEvent.objects.filter(kind="login_ok", user="boss").exists())
        self.client.post("/settings/?tab=admins", {"act": "admin_add", "username": "newadmin", "password": "Zq8#another-pass"})
        self.assertTrue(SecurityEvent.objects.filter(kind="admin_add", detail="newadmin", user="boss").exists())
        self.assertIn("رویدادهای امنیتی", self.client.get("/settings/?tab=admins").content.decode())

    def test_denied_action_logged_and_secrets_never_stored(self):
        self.client.login(username="u", password="Xk9#long-pass-2")
        self.client.post("/settings/", {"act": "admin_add", "username": "x", "password": "y"})
        self.assertTrue(SecurityEvent.objects.filter(kind="denied", user="u").exists())
        SecurityEvent.log("import", detail="token=ghp_" + "a" * 36)
        self.assertNotIn("a" * 36, SecurityEvent.objects.latest("at").detail)


class Health(TestCase):
    def test_problems_and_one_notice_per_day(self):
        from core import health
        from core.models import Notice
        cache.clear()
        s = {"db": True, "disk_free_pct": 4.0, "ram_total_mb": 2000, "ram_free_mb": 90, "load1": 9.0, "cpus": 1}
        self.assertEqual(health.problems(s), ["disk", "ram", "cpu"])
        with mock.patch.object(health, "snapshot", return_value={**s, "problems": health.problems(s)}):
            self.assertEqual(health.watch(), ["disk", "ram", "cpu"]); self.assertEqual(health.watch(), [])
        self.assertEqual(Notice.objects.count(), 3)

    def test_healthz_public_shape_has_no_numbers(self):
        r = self.client.get("/healthz")
        self.assertIn(r.status_code, (200, 503)); j = r.json()
        self.assertEqual(set(j), {"ok", "problems"})
        User.objects.create_superuser("a", "", "p"); self.client.login(username="a", password="p")
        self.assertIn("detail", self.client.get("/healthz").json())


class Isolation(SimpleTestCase):
    def test_every_install_gets_its_own_secrets_project_and_volumes(self):
        inst = open(os.path.join(HERE, "deploy", "install.sh")).read()
        for k in ("SECRET_KEY=$(rand_hex", "FERNET_KEY=$(openssl rand", "DB_PASSWORD=$(rand_hex", "WA_SECRET=$(rand_hex", "SETUP_TOKEN=$(rand_hex", "COMPOSE_PROJECT_NAME=$PROJECT"):
            self.assertIn(k, inst)
        y = open(os.path.join(HERE, "docker-compose.yml")).read()
        self.assertNotIn("container_name", y)                 # names come from the per-install project, never fixed
        self.assertNotIn("external: true", y)                 # no volume/network shared between installs
        self.assertIn("internal: true", y)                    # the database network has no way out
