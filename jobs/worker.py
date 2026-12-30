import traceback
from core.redact import redact
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import Job

HANDLERS = {}
LOOSE = set()   # kinds that talk to slow services: run outside a transaction, so they never hold row locks


class Retry(Exception):
    """Reschedule without counting a failure (rate limit, throttle)."""
    def __init__(self, seconds):
        super().__init__(seconds)
        self.seconds = seconds


def handler(kind, loose=False):
    def d(f):
        HANDLERS[kind] = f
        if loose:
            LOOSE.add(kind)
        return f
    return d


def maybe_sent(e):
    """True when the connection broke after the request left: the message may have arrived, so sending it again could duplicate it."""
    import requests
    from urllib3.exceptions import ProtocolError
    return isinstance(e, requests.ReadTimeout) or bool(e.args) and isinstance(e.args[0], ProtocolError)


def _in(q, kinds, skip):
    return q.filter(kind__in=kinds) if kinds else q.exclude(kind__in=skip)


def _run(job):
    try:
        if job.kind in LOOSE:
            HANDLERS[job.kind](job.payload)
        else:
            with transaction.atomic():   # savepoint: a failing handler is rolled back whole, the job row can still be saved
                HANDLERS[job.kind](job.payload)
        job.status = "done"
    except Retry as r:
        job.status, job.run_at = "queued", timezone.now() + timedelta(seconds=min(r.seconds, 3600))
    except Exception:
        job.attempts += 1
        job.error = redact(traceback.format_exc())[-2000:]
        job.status = "failed" if job.attempts >= 5 else "queued"
        job.run_at = timezone.now() + timedelta(minutes=2 ** job.attempts)
    job.save()


def run_once(kinds=(), skip=()):
    with transaction.atomic():
        job = _in(Job.objects.select_for_update(skip_locked=True).filter(status="queued", run_at__lte=timezone.now()), kinds, skip).order_by("run_at").first()
        if not job:
            return False
        if job.kind not in LOOSE:
            _run(job)
            return True
        Job.objects.filter(pk=job.pk).update(status="running")
    _run(job)
    return True


def requeue(kinds=(), skip=()):
    """Jobs a crash or restart left half-way. Only the lane that owns these kinds may call it."""
    _in(Job.objects.filter(status="running"), kinds, skip).update(status="queued")
