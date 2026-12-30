import logging
import time
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from jobs.models import Job, enqueue
from jobs.worker import run_once
import automation.handlers  # noqa: F401  registers the reply handlers
import insights.ai  # noqa: F401  registers the AI analysis handler
import insights.sync  # noqa: F401  registers the analytics sync handler
import insights.news  # noqa: F401  registers the daily algorithm-news handler
import inbox.ig  # noqa: F401  registers the Instagram mirror handler
import inbox.wa  # noqa: F401  registers the WhatsApp mirror handler


class Command(BaseCommand):
    help = "Run the job worker + periodic pacer/sync"

    def handle(self, *a, **kw):
        while True:
            try:
                busy = self.tick()
            except Exception:  # noqa: BLE001  never let one bad job or a DB restart kill the loop
                logging.getLogger(__name__).exception("worker tick failed")
                from django.db import connection
                connection.close()
                busy = False
            if not busy:
                time.sleep(1)

    _next = {}

    def tick(self):
        now = timezone.now()
        for kind, every in (("pace", timedelta(seconds=5)), ("sync", timedelta(hours=1)), ("igsync", timedelta(minutes=3)), ("insights", timedelta(hours=3)), ("algo_news", timedelta(hours=24))):
            if now >= self._next.get(kind, now):
                # one queued copy at a time, whatever the number of worker processes or restarts
                if not Job.objects.filter(kind=kind, status="queued").exists():
                    enqueue(kind, {})
                self._next[kind] = now + every
        if now >= self._next.get("clean", now):
            Job.objects.filter(status="done", run_at__lt=now - timedelta(days=2)).delete()
            Job.objects.filter(kind="pace", status="done", run_at__lt=now - timedelta(minutes=30)).delete()  # one per 5 s: keep the table small
            self._next["clean"] = now + timedelta(minutes=30)
        return run_once()
