"""Client for the internal Baileys sidecar (unofficial WhatsApp Web; user accepted ban risk)."""
import os
import requests
from jobs.worker import Retry, maybe_sent

BASE = os.environ.get("WA_URL", "http://wa:3000")


def _h():
    return {"X-WA-Secret": os.environ.get("WA_SECRET", "")}


def _req(method, path, timeout=20, **kw):
    try:
        r = requests.request(method, BASE + path, headers=_h(), timeout=timeout, **kw)
    except requests.RequestException as e:
        if path.startswith("/send") and maybe_sent(e):   # it may already be on the phone: a resend would be a duplicate message
            raise RuntimeError("ارسال پاسخ نداد؛ شاید رسیده باشد، دوباره فرستاده نشد") from None
        raise Retry(30) from None
    if r.status_code == 500 and path.startswith("/send"):   # 503 = not connected (wait); 500 = this message was refused, never loop on it
        raise RuntimeError("واتس‌اپ این پیام را نپذیرفت")
    if r.status_code >= 500:
        raise Retry(30)
    r.raise_for_status()
    return r.json() if r.content else {}


def status():
    try:
        return _req("GET", "/status")
    except Exception:
        return {"status": "offline"}


def qr():
    return _req("GET", "/qr").get("dataUrl")


def read(jid, msg_id):
    return _req("POST", "/read", json={"jid": jid, "id": msg_id})


def typing(jid, ms):
    return _req("POST", "/typing", json={"jid": jid, "ms": int(ms)})


def send(jid, text):
    return _req("POST", "/send", json={"jid": jid, "text": text})


def logout():
    return _req("POST", "/logout")


def reconnect():
    return _req("POST", "/reconnect")


def send_voice(jid, path):
    import base64
    with open(path, "rb") as f:
        return _req("POST", "/send-voice", json={"jid": jid, "b64": base64.b64encode(f.read()).decode()})


def send_file(jid, kind, path, name, meta=None):
    import base64
    m = meta or {}
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return _req("POST", "/send-file", timeout=120, json={"jid": jid, "kind": kind, "name": name, "mime": "image/png" if path.endswith(".png") else "image/jpeg",
                                                         "w": m.get("w"), "h": m.get("h"), "thumb": m.get("thumb"), "b64": b64})
