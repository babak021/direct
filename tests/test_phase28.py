"""P2 stability: timezone from settings, temp cleanup, compose hardening."""
import json
import os
import subprocess
import tempfile
import time
from datetime import datetime, time as dtime
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, override_settings

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Timezone(SimpleTestCase):
    def test_work_hours_follow_settings_time_zone(self):
        from automation import humanize
        b = SimpleNamespace(work_start=dtime(9), work_end=dtime(17))
        t = datetime(2026, 1, 5, 10, 0, tzinfo=ZoneInfo("UTC"))           # 10:00 UTC
        with override_settings(TIME_ZONE="UTC"):
            self.assertTrue(humanize.is_open(t, b))
        with override_settings(TIME_ZONE="America/New_York"):             # 05:00 there
            self.assertFalse(humanize.is_open(t, b))
        with override_settings(TIME_ZONE="Asia/Tehran"):                  # 13:30 there
            self.assertTrue(humanize.is_open(t, b))

    def test_no_hardcoded_zone_left(self):
        out = subprocess.run(["grep", "-rn", "Asia/Tehran", "--include=*.py", "automation", "core", "direct", "publishing", "inbox", "insights", "channels_", "jobs"],
                             cwd=HERE, capture_output=True, text=True).stdout
        self.assertEqual(out, "")


class TempCleanup(SimpleTestCase):
    def test_only_old_own_files_are_removed(self):
        from automation.handlers import clean_tmp
        d, m = tempfile.mkdtemp(), tempfile.mkdtemp()
        old = time.time() - 7 * 3600
        files = {"tmpold": (d, old), "tmpnew": (d, time.time()), "keep.txt": (d, old), "a.part": (m, old), "b.jpg": (m, old)}
        for n, (base, t) in files.items():
            p = os.path.join(base, n); open(p, "w").write("x"); os.utime(p, (t, t))
        with mock.patch("tempfile.gettempdir", return_value=d), override_settings(MEDIA_ROOT=m):
            self.assertEqual(clean_tmp(), 2)
        self.assertEqual(sorted(os.listdir(d)), ["keep.txt", "tmpnew"]); self.assertEqual(os.listdir(m), ["b.jpg"])


class ComposeHardening(SimpleTestCase):
    def setUp(self):
        import re
        self.y = open(os.path.join(HERE, "docker-compose.yml")).read()
        self.re = re

    def test_images_pinned_by_digest(self):
        for line in self.y.splitlines():
            if line.strip().startswith("image:"):
                self.assertRegex(line, r"@sha256:[0-9a-f]{64}", line)
        for df in ("Dockerfile", "wa/Dockerfile"):
            self.assertRegex(open(os.path.join(HERE, df)).readline(), r"^FROM \S+@sha256:[0-9a-f]{64}")

    def test_every_service_has_limits_and_healthcheck(self):
        blocks = self.re.split(r"\n  (?=[a-z]+:\n)", self.y.split("\nservices:\n", 1)[1].split("\nnetworks:", 1)[0])
        names = []
        for b in blocks:
            name = b.split(":", 1)[0].strip(); names.append(name)
            for k in ("mem_limit:", "pids_limit:", "healthcheck:"):
                self.assertIn(k, b, f"{name} lacks {k}")
        self.assertEqual(sorted(names), ["caddy", "db", "wa", "web", "worker"])
        self.assertIn("read_only: true", self.y)
