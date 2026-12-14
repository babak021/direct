"""Studio AI image/video (5.8.0): dedicated models on the studio gateway, real-image check, background video jobs."""
import base64
import json
import os
import tempfile
import time
from unittest import mock
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from core import studio_ai
from core.models import Setting

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
MP4 = b"\0\0\0\x18ftypmp42" + b"\0" * 64
HTML = b"<!DOCTYPE HTML PUBLIC><html><title>404 Not Found</title></html>"


def resp(status=200, js=None, content=b""):
    r = mock.Mock(status_code=status, content=content or json.dumps(js or {}).encode())
    r.json.return_value = js or {}
    r.raise_for_status = mock.Mock(side_effect=None if status < 400 else Exception(status))
    return r


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.tmp = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=self.tmp)
        o.enable()
        self.addCleanup(o.disable)
        Setting.put("studio_ai_url", "http://gw:20128/v1")
        Setting.put("studio_ai_model", "Free")
        self.su = User.objects.create_superuser("su", password="Su-pass-12345!")


class Images(Base):
    def test_sniff_rejects_an_html_error_page(self):
        self.assertEqual(studio_ai.sniff_image(PNG[:16]), "image/png")
        self.assertEqual(studio_ai.sniff_image(b"\xff\xd8\xff\xe0" + b"\0" * 12), "image/jpeg")
        self.assertIsNone(studio_ai.sniff_image(HTML[:16]))

    def test_image_model_turns_the_tab_on_and_is_used(self):
        self.assertFalse(studio_ai.caps()["image"])
        studio_ai.set_media_model("image", "gemini/gemini-3.1-flash-image")
        self.assertTrue(studio_ai.caps()["image"])
        with mock.patch("core.studio_ai.requests.post", return_value=resp(js={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})) as p:
            src = studio_ai.image("tea", "1024x1024")
        self.assertTrue(src.startswith("data:image/png;base64,"))
        self.assertEqual(p.call_args.kwargs["json"]["model"], "gemini/gemini-3.1-flash-image")

    def test_html_inside_b64_is_an_error_not_an_image(self):
        studio_ai.set_media_model("image", "veo-free/nano-banana")
        bad = base64.b64encode(HTML).decode()[:-1]          # also not padded, like the real gateway answer
        with mock.patch("core.studio_ai.requests.post", return_value=resp(js={"data": [{"b64_json": bad}]})):
            with self.assertRaises(studio_ai.NotReady):
                studio_ai.image("tea", "1024x1024")

    def test_image_url_is_fetched_through_the_safe_fetcher(self):
        studio_ai.set_media_model("image", "m")
        with mock.patch("core.studio_ai.requests.post", return_value=resp(js={"data": [{"url": "https://cdn.example.com/a.png"}]})), \
                mock.patch("insights.news.fetch_bytes", return_value=(PNG, None)) as fb:
            self.assertTrue(studio_ai.image("x", "1024x1024").startswith("data:image/png"))
        fb.assert_called_once()

    def test_model_form_is_superuser_only_and_sanitised(self):
        admin = User.objects.create_user("ad", password="Ad-pass-12345!")
        self.client.force_login(admin)
        self.assertEqual(self.client.post("/studio/images/", {"act": "model", "model": "x"}).status_code, 403)
        self.assertNotIn("act\" value=\"model", self.client.get("/studio/images/").content.decode())
        self.client.force_login(self.su)
        self.client.post("/studio/videos/", {"act": "model", "model": "xai/grok-imagine-video<script>"})
        self.assertEqual(Setting.get("studio_video_model"), "xai/grok-imagine-videoscript")
        self.assertNotIn("فعال نمی‌باشد", self.client.get("/studio/videos/").content.decode())


class Videos(Base):
    def setUp(self):
        super().setUp()
        studio_ai.set_media_model("video", "xai/grok-imagine-video")
        self.client.force_login(self.su)

    def start(self, **extra):
        r = self.client.post("/studio/ai/video/", {"prompt": "tea steam", "ar": "9:16", "seconds": "8", **extra})
        return r, r.json()

    def run_job(self, vid, post, get=None):
        from jobs.models import Job
        job = Job.objects.get(kind="studio_video")
        with mock.patch("core.studio_ai.requests.post", side_effect=post) as p, \
                mock.patch("core.studio_ai.requests.get", side_effect=get or []), mock.patch("core.studio_ai.time.sleep"):
            studio_ai._video_run(job.payload, studio_ai.cfg(), "xai/grok-imagine-video")
        return p

    def test_inline_clip_becomes_a_downloadable_file(self):
        r, j = self.start()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(f"/studio/ai/video/{j['id']}/").json()["state"], "running")
        self.assertEqual(self.client.get(f"/studio/ai/video/{j['id']}/file/").status_code, 404)
        url = "data:video/mp4;base64," + base64.b64encode(MP4).decode()
        p = self.run_job(j["id"], [resp(js={"id": "v1", "status": "completed", "video": {"url": url}})])
        self.assertEqual(p.call_args.kwargs["json"]["model"], "xai/grok-imagine-video")
        st = self.client.get(f"/studio/ai/video/{j['id']}/").json()
        self.assertEqual(st["state"], "done")
        f = self.client.get(st["src"])
        self.assertEqual(b"".join(f.streaming_content), MP4)

    def test_async_job_is_polled_then_downloaded_safely(self):
        _, j = self.start()
        with mock.patch("insights.news.fetch_bytes", return_value=(MP4, None)):
            self.run_job(j["id"], [resp(js={"request_id": "r9", "status": "pending"})],
                         get=[resp(js={"status": "pending"}), resp(js={"status": "done", "video": {"url": "https://cdn.x.ai/v.mp4"}})])
        self.assertEqual(self.client.get(f"/studio/ai/video/{j['id']}/").json()["state"], "done")

    def test_failure_is_reported_once_and_never_retried(self):
        _, j = self.start()
        p = self.run_job(j["id"], [resp(status=502)])
        self.assertEqual(p.call_count, 1)
        st = self.client.get(f"/studio/ai/video/{j['id']}/").json()
        self.assertEqual(st["state"], "failed")
        self.assertNotIn("502", st["error"])

    def test_non_mp4_answer_fails(self):
        _, j = self.start()
        self.run_job(j["id"], [resp(content=HTML, js=None)])
        self.assertEqual(self.client.get(f"/studio/ai/video/{j['id']}/").json()["state"], "failed")

    def test_stale_run_reports_failed_and_bad_ids_are_refused(self):
        _, j = self.start()
        p = studio_ai._vpath(j["id"], "run")
        os.utime(p, (time.time() - 3600, time.time() - 3600))
        self.assertEqual(self.client.get(f"/studio/ai/video/{j['id']}/").json()["state"], "failed")
        self.assertEqual(self.client.get("/studio/ai/video/zz..etc/").json()["state"], "failed")

    def test_daily_cap_and_start_image_check(self):
        r, j = self.start(image=mock_file(HTML))
        self.assertEqual(r.status_code, 400)
        for _ in range(5):
            self.assertEqual(self.start()[0].status_code, 200)
        self.assertEqual(self.start()[0].status_code, 429)

    def test_worker_registers_the_handler(self):
        import jobs.management.commands.runworker  # noqa: F401
        from jobs.worker import HANDLERS
        self.assertIn("studio_video", HANDLERS)


def mock_file(data):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile("a.png", data, content_type="image/png")
