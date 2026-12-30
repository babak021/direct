import logging
import signal
import threading
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from jobs.models import Job, enqueue
from jobs.worker import requeue, run_once
import automation.handlers  # noqa: F401  registers the reply handlers
import publishing.service  # noqa: F401  registers the delayed post submit
import insights.ai  # noqa: F401  registers the AI analysis handler
import insights.sync  # noqa: F401  registers the analytics sync handler
import insights.news  # noqa: F401  registers the daily algorithm-news handler
import inbox.ig  # noqa: F401  registers the Instagram mirror handler
import inbox.wa  # noqa: F401  registers the WhatsApp mirror handler


# One thread per lane: a slow model or a throttled provider must never delay receiving and sending messages.
LANES = {"live": ("pace", "event", "wamirror"), "think": ("think",), "ai": ("ai",), "slow": ()}   # slow = everything else
FAST = sum(LANES.values(), ())


class Command(BaseCommand):
    help = "Run the job worker + periodic pacer/sync"

    def handle(self, *a, **kw):
        self.stop = threading.Event()
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: self.stop.set())   # finish the message being sent, then leave
        ts = [threading.Thread(target=self.loop, args=(k,), daemon=True) for k in LANES if k != "live"]
        for t in ts:
            t.start()
        self.loop("live")
        for t in ts:   # whatever is still running after this is queued again at the next start
            t.join(8)

    def loop(self, lane):
        stale = True
        while not self.stop.is_set():
            try:
                if stale:
                    self.recover(lane)
                    stale = False
                busy = self.tick(lane)
            except Exception:  # noqa: BLE001  never let one bad job or a DB restart kill the loop
                logging.getLogger(__name__).exception("worker tick failed")
                from django.db import connection
                connection.close()
                busy, stale = False, True
            if not busy:
                self.stop.wait(1)

    @staticmethod
    def recover(lane):
        requeue(LANES[lane], FAST)
        if lane == "live":
            automation.handlers.recover_sending()

    _next = {}

    def tick(self, lane="live"):
        if lane != "live":
            return run_once(LANES[lane], FAST)
        now = timezone.now()
        for kind, every in (("pace", timedelta(seconds=5)), ("sync", timedelta(hours=1)), ("igsync", timedelta(minutes=3)), ("insights", timedelta(hours=3)), ("algo_news", timedelta(hours=24))):
            if now >= self._next.get(kind, now):
                # one queued copy at a time, whatever the number of worker processes or restarts
                if not Job.objects.filter(kind=kind, status__in=("queued", "running")).exists():
                    enqueue(kind, {})
                self._next[kind] = now + every
        if now >= self._next.get("clean", now):
            Job.objects.filter(status="done", run_at__lt=now - timedelta(days=2)).delete()
            Job.objects.filter(kind="pace", status="done", run_at__lt=now - timedelta(minutes=30)).delete()  # one per 5 s: keep the table small
            Job.objects.filter(status="failed", run_at__lt=now - timedelta(days=30)).delete()
            self._next["clean"] = now + timedelta(minutes=30)
        return run_once(LANES["live"])
