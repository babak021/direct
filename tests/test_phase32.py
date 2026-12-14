"""Studio AI images/videos via the server's Hermes (5.9.0): the panel keeps a queue, Hermes polls it through `manage.py studio`."""
import io
import json
import os
import tempfile
import time
from unittest import mock
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from core import studio_ai

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
MP4 = b"\0\0\0\x18ftypmp42" + b"\0" * 64
HTML = b"<!DOCTYPE HTML PUBLIC><html><title>404 Not Found</title></html>"


def cmd(*a, stdin=b""):
    out = io.StringIO()
    with mock.patch("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin))):
        call_command("studio", *a, stdout=out)
    return out.getvalue().strip()


class Base(TestCase):
    def setUp(self):
        cache.clear()
        o = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        o.enable()
        self.addCleanup(o.disable)
        self.client.force_login(User.objects.create_user("u", password="U-pass-12345!"))

    def ask(self, kind="image", **extra):
        r = self.client.post("/studio/ai/job/", {"kind": kind, "prompt": "چای ایرانی", "ar": "9:16", **extra})
        return r.status_code, r.json()

    def st(self, jid):
        return self.client.get(f"/studio/ai/job/{jid}/").json()


class Caps(Base):
    def test_tabs_follow_what_hermes_reports_and_its_heartbeat(self):
        self.assertEqual(studio_ai.caps()["image"], False)
        self.assertIn("هرمس این سرور به پنل وصل نیست", self.client.get("/studio/images/").content.decode())
        self.assertEqual(self.ask()[0], 503)
        cmd("caps", "--image", "on", "--video", "off")
        self.assertEqual((studio_ai.caps()["image"], studio_ai.caps()["video"]), (True, False))
        self.assertNotIn("فعال نمی‌باشد", self.client.get("/studio/images/").content.decode())
        self.assertIn("ساخت ویدیو را پشتیبانی نمی‌کنند", self.client.get("/studio/videos/").content.decode())
        cache.delete("studio_hermes_seen")            # Hermes stopped polling
        self.assertFalse(studio_ai.caps()["image"])

    def test_caps_needs_a_flag(self):
        with self.assertRaises(CommandError):
            cmd("caps")


class Queue(Base):
    def setUp(self):
        super().setUp()
        cmd("caps", "--image", "on", "--video", "on")

    def test_image_round_trip(self):
        code, j = self.ask(image=SimpleUploadedFile("p.png", PNG, content_type="image/png"))
        self.assertEqual(code, 200)
        self.assertEqual(self.st(j["id"])["state"], "waiting")
        self.assertEqual(cmd("pending"), j["id"])
        req = json.loads(cmd("next"))
        self.assertEqual((req["id"], req["kind"], req["prompt"], req["ar"]), (j["id"], "image", "چای ایرانی", "9:16"))
        self.assertTrue(req["image"].startswith("data:image/png;base64,"))
        self.assertEqual(cmd("pending"), "none")
        self.assertEqual(cmd("next"), "{}")
        self.assertEqual(self.st(j["id"])["state"], "running")
        self.assertEqual(cmd("done", j["id"], stdin=PNG), "saved png")
        s = self.st(j["id"])
        self.assertEqual((s["state"], s["mime"]), ("done", "image/png"))
        f = self.client.get(s["src"])
        self.assertEqual(b"".join(f.streaming_content), PNG)

    def test_wrong_files_are_refused(self):
        _, i = self.ask("image")
        _, v = self.ask("video", seconds="8")
        cmd("next"), cmd("next")
        with self.assertRaises(CommandError):
            cmd("done", i["id"], stdin=HTML)              # an error page is not an image
        with self.assertRaises(CommandError):
            cmd("done", v["id"], stdin=PNG)               # a video request needs an mp4
        self.assertEqual(cmd("done", v["id"], stdin=MP4), "saved mp4")
        with self.assertRaises(CommandError):
            cmd("done", v["id"], stdin=MP4)               # already finished
        with self.assertRaises(CommandError):
            cmd("done", "../../etc/passwd", stdin=PNG)

    def test_fail_reason_reaches_the_user(self):
        _, j = self.ask("video")
        cmd("next")
        cmd("fail", j["id"], "مدل‌های این سرور ویدیو نمی‌سازند")
        self.assertEqual(self.st(j["id"]), {"state": "failed", "error": "مدل‌های این سرور ویدیو نمی‌سازند"})

    def test_unclaimed_and_stuck_requests_expire(self):
        _, a = self.ask()
        _, b = self.ask()
        cmd("next")                                        # a taken, b waiting
        old = time.time() - 3600
        for jid, ext in ((a["id"], "run"), (b["id"], "req")):
            os.utime(studio_ai._p(jid, ext), (old, old))
        self.assertEqual(self.st(a["id"])["state"], "failed")
        self.assertEqual(self.st(b["id"])["state"], "failed")
        self.assertEqual(cmd("pending"), "none")

    def test_two_pollers_never_get_the_same_request(self):
        self.ask()
        self.assertNotEqual(cmd("next"), "{}")
        self.assertEqual(cmd("next"), "{}")

    def test_limits(self):
        self.assertEqual(self.ask(image=SimpleUploadedFile("x.png", HTML))[0], 400)
        self.assertEqual(self.client.post("/studio/ai/job/", {"kind": "shell", "prompt": "x"}).status_code, 400)
        self.assertEqual(self.client.post("/studio/ai/job/", {"kind": "image", "prompt": " "}).status_code, 400)
        for _ in range(5):
            self.assertEqual(self.ask("video")[0], 200)
        self.assertEqual(self.ask("video")[0], 429)
        self.assertEqual(self.client.get("/studio/ai/job/zz/file/").status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post("/studio/ai/job/", {"kind": "image", "prompt": "x"}).status_code, 302)
