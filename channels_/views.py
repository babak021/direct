import base64
import hashlib
import hmac
import json
import os
import re
import time
from django.db import IntegrityError, transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from core.models import Setting
from jobs.models import enqueue
from automation.models import SeenEvent


def _clean(x):
    """PostgreSQL refuses NUL and lone surrogates: one such message must not make the hook fail (and be retried) forever."""
    if isinstance(x, str):
        return x.replace("\0", "").encode("utf-8", "ignore").decode()
    if isinstance(x, list):
        return [_clean(i) for i in x]
    return {_clean(k): _clean(v) for k, v in x.items()} if isinstance(x, dict) else x


def _json(req):
    try:
        ev = _clean(json.loads(req.body))
    except (ValueError, RecursionError):
        return None
    return ev if isinstance(ev, dict) else None


def _once(event_id):
    try:
        with transaction.atomic():
            SeenEvent.objects.create(id=event_id[:160])
        return True
    except IntegrityError:
        return False


def _accept(event_id, payload):
    with transaction.atomic():   # marked as seen only together with its job: a failure in between lets the provider's retry through
        if not _once(event_id):
            return HttpResponse("dup")
        enqueue("event", payload)
    return HttpResponse("ok")


def _zernio_signed(req, secret):
    """v2 webhooks (what `configure` creates) sign as Standard Webhooks; v1 ones send a hex HMAC of the body."""
    sigs = req.headers.get("webhook-signature")
    if sigs is None:
        mac = hmac.new(secret.encode(), req.body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(mac.encode(), req.headers.get("X-Zernio-Signature", "").encode())
    ts = req.headers.get("webhook-timestamp", "")
    if not re.fullmatch(r"[0-9]{1,12}", ts) or abs(time.time() - int(ts)) > 300:   # replay window
        return False
    key = secret.encode()
    if secret.startswith("whsec_"):
        try:
            key = base64.b64decode(secret[6:], validate=True)
        except ValueError:
            pass   # a custom secret that is not base64 is used as text
    mac = hmac.new(key, f"{req.headers.get('webhook-id', '')}.{ts}.".encode() + req.body, hashlib.sha256).digest()
    want = b"v1," + base64.b64encode(mac)
    return any(hmac.compare_digest(want, x.encode()) for x in sigs.split())


@csrf_exempt
@require_POST
def zernio_hook(req):
    from django.conf import settings
    secret = settings.ZERNIO_WEBHOOK_SECRET or Setting.get("zernio_webhook_secret", "")
    if not secret or not _zernio_signed(req, secret):
        return HttpResponseBadRequest("bad signature")
    ev = _json(req)
    if ev is None:
        return HttpResponseBadRequest("bad body")
    return _accept(f"z:{ev.get('id') or hashlib.sha256(req.body).hexdigest()}", {"src": "zernio", "ev": ev})  # id-less event: dedupe by body, never by None


@csrf_exempt
@require_POST
def wa_hook(req):
    secret = os.environ.get("WA_SECRET", "")
    if not secret or not hmac.compare_digest(secret.encode(), req.headers.get("X-WA-Secret", "").encode()):
        return HttpResponseForbidden()
    ev = _json(req)
    if ev is None:
        return HttpResponseBadRequest("bad body")
    if ev.get("t") == "batch":  # mirror batch (dedupe is per WhatsApp message id, in the handler)
        if isinstance(ev.get("items"), list):
            enqueue("wamirror", {"items": ev["items"][:200]})
        return HttpResponse("ok")
    return _accept(f"wa:{ev.get('id')}", {"src": "wa", "ev": ev})


@csrf_exempt
@require_POST
def tg_hook(req, account_id):
    secret = Setting.get(f"tg_hook_{account_id}", "")
    if not secret or not hmac.compare_digest(secret.encode(), req.headers.get("X-Telegram-Bot-Api-Secret-Token", "").encode()):
        return HttpResponseForbidden()
    ev = _json(req)
    if ev is None:
        return HttpResponseBadRequest("bad body")
    return _accept(f"tg:{account_id}:{ev.get('update_id')}", {"src": "tg", "account": account_id, "ev": ev})
