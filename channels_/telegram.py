import secrets
import requests
from django.conf import settings
from django.db import transaction
from jobs.worker import Retry, maybe_sent

API = "https://api.telegram.org/bot{}/{}"


def api(token, method, **data):
    try:
        r = requests.post(API.format(token, method), json=data, timeout=20).json()
    except (requests.RequestException, ValueError) as e:
        if method.startswith("send") and maybe_sent(e):   # may have been delivered: never resend (duplicate)
            raise RuntimeError("تلگرام پاسخ نداد؛ شاید رسیده باشد، دوباره فرستاده نشد") from None
        raise Retry(30) from None
    if not r.get("ok"):
        if r.get("error_code") == 429:
            raise Retry(int(r.get("parameters", {}).get("retry_after", 10)))
        raise ValueError(r.get("description", "خطای تلگرام"))
    return r["result"]


def connect(account, token):
    me = api(token, "getMe")
    account.external_id, account.username = str(me["id"]), me.get("username", "")
    account.set_token(token)
    account.full_clean()
    hook_secret = secrets.token_hex(24)
    from core.models import Setting
    # all or nothing: a refused webhook must not leave a bot that looks connected but never receives a message
    with transaction.atomic():
        account.save()
        # register first, store after: if Telegram refuses, the old secret (still the one Telegram sends) keeps working
        api(token, "setWebhook", url=f"{settings.PUBLIC_URL}/hooks/tg/{account.id}/",
            secret_token=hook_secret, allowed_updates=["message", "callback_query"])
        Setting.put(f"tg_hook_{account.id}", hook_secret, secret=True)


def typing(account, chat_id):
    api(account.token(), "sendChatAction", chat_id=chat_id, action="typing")


def send(account, chat_id, text, buttons=None):
    extra = {}
    if buttons:
        extra["reply_markup"] = {"inline_keyboard": [[
            {"text": b["title"], **({"url": b["url"]} if b.get("url") else {"callback_data": (b.get("payload") or b["title"])[:64]})}
        ] for b in buttons]}
    return api(account.token(), "sendMessage", chat_id=chat_id, text=text, **extra)


def _upload(account, chat_id, method, field, path, name):
    try:
        with open(path, "rb") as f:
            r = requests.post(API.format(account.token(), method), data={"chat_id": chat_id}, files={field: (name, f)}, timeout=120).json()
    except (requests.RequestException, ValueError) as e:
        if maybe_sent(e):
            raise RuntimeError("تلگرام پاسخ نداد؛ شاید رسیده باشد، دوباره فرستاده نشد") from None
        raise Retry(30) from None
    if not r.get("ok"):
        if r.get("error_code") == 429:
            raise Retry(int(r.get("parameters", {}).get("retry_after", 10)))
        raise ValueError(r.get("description", "خطای تلگرام"))
    return r["result"]


def send_voice(account, chat_id, path):
    return _upload(account, chat_id, "sendVoice", "voice", path, "voice.ogg")


def send_file(account, chat_id, kind, path, name):
    if kind == "image":
        return _upload(account, chat_id, "sendPhoto", "photo", path, "photo" + path[-4:])
    return _upload(account, chat_id, "sendDocument", "document", path, name + ".pdf")
