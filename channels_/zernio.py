"""The only module that knows Zernio URLs (swap provider = rewrite this file)."""
import uuid
import requests
from core.models import Setting
from jobs.worker import Retry

V2 = "https://api.zernio.com/v2"
V1 = "https://zernio.com/api/v1"  # connect is still documented on v1


class ZernioError(Exception):
    def __init__(self, msg, code="", status=0):
        super().__init__(msg)
        self.code, self.status = code, status


COOL = "zernio:cooldown"   # shared by web + worker (DB cache): after a 429 nobody calls Zernio until it ends


def _cooldown(seconds):
    from django.core.cache import cache
    import time
    s = max(5, min(int(seconds or 15), 3600))
    cache.set(COOL, time.time() + s, s)
    return s


def api_key():
    from django.conf import settings
    return settings.ZERNIO_API_KEY or Setting.get("zernio_key")


def call(method, path, base=V2, idem=None, key=None, cosmetic=False, **kw):
    from django.core.cache import cache
    import time
    key = key or api_key()
    if not key:
        raise ZernioError("سرویس اتصال پیکربندی نشده است", "no_key")
    until = cache.get(COOL)
    if until and until > time.time():
        raise Retry(int(until - time.time()) + 1)
    h = {"Authorization": f"Bearer {key}"}
    if method != "GET":
        h["Idempotency-Key"] = idem or str(uuid.uuid4())
    try:
        r = requests.request(method, base + path, headers=h, timeout=5 if cosmetic else 30, **kw)
    except requests.RequestException:
        raise Retry(60)
    if r.status_code == 429 and cosmetic:   # a typing dot must never pause the real sends
        raise Retry(60)
    if r.status_code == 429:
        try:
            wait = int(float(r.headers.get("Retry-After", 15)))
        except ValueError:
            wait = 15
        raise Retry(_cooldown(wait))
    if r.status_code >= 500:
        raise Retry(60)
    body = r.json() if r.content else {}
    if r.status_code >= 400:
        e = body.get("error") if isinstance(body.get("error"), dict) else {"message": body.get("error")}
        raise ZernioError(e.get("message") or r.text[:300], "bad_key" if r.status_code == 401 else e.get("code", ""), r.status_code)
    post = body.get("post") if isinstance(body, dict) else None
    if r.status_code == 207 or (isinstance(post, dict) and post.get("status") == "failed"):
        raise ZernioError(str((post or {}).get("platforms"))[:500], "publish_failed")
    return body


def pages(path, most=400, wait=True, **params):
    """Every row of a cursor-paged list, slowly: bulk reads must not use up the rate limit the live replies need.
    wait=False: a throttled provider ends the read (Retry) instead of sleeping."""
    import time
    for _ in range(most):
        for left in range(8, -1, -1):
            try:
                r = call("GET", path, params=params)
                break
            except Retry as e:
                if not left or not wait:
                    raise
                time.sleep(min(e.seconds, 120))
        yield from r.get("data", [])
        cur = (r.get("pagination") or {}).get("nextCursor")
        if not cur:
            return
        params["cursor"] = cur
        time.sleep(1)


def accounts(key=None):
    return call("GET", "/accounts", key=key).get("data", [])


def default_profile(key=None):
    rows = call("GET", "/profiles", key=key).get("data", [])
    d = next((p for p in rows if p.get("isDefault")), rows[0] if rows else None)
    return d and d["id"]


def connect_url(platform, redirect):
    r = call("GET", f"/connect/{platform}", base=V1,
             params={"profileId": Setting.get("zernio_profile"), "redirect_url": redirect, "welcome": "false"})
    return r["authUrl"]


def disconnect(account_id):
    return call("DELETE", f"/accounts/{account_id}")


def _buttons(xs):
    return [{"type": "url", "title": x["title"], "url": x["url"]} if x.get("url")
            else {"type": "postback", "title": x["title"], "payload": x.get("payload", x["title"])} for x in xs][:3]


def send_dm(account_id, conversation_id, text, buttons=None, attachment=None, tag=None, idem=None):
    b = {"accountId": account_id, "conversationId": conversation_id}
    if text:
        b["message"] = text
    if buttons:
        b["buttons"] = _buttons(buttons)
    if attachment:
        b["attachmentUrl"] = attachment
        kind = {".m4a": "audio", ".jpg": "image", ".png": "image", ".pdf": "file"}.get(attachment[-4:].lower())
        if kind:
            b["attachmentType"] = kind
    if tag:
        b["messageTag"] = tag
    return call("POST", "/messages", json=b, idem=idem)


def private_reply(comment_id, text, idem, buttons=None):
    body = {"text": text, **({"buttons": _buttons(buttons)} if buttons else {})}
    return call("POST", f"/comments/{comment_id}/private-replies", json=body, idem=idem)


def public_reply(comment_id, text, idem):
    return call("POST", f"/comments/{comment_id}/replies", json={"text": text}, idem=idem)


def mark_read(conv):
    return call("POST", f"/conversations/{conv}/reads", cosmetic=True)


def typing(conv):
    return call("POST", f"/conversations/{conv}/typing-indicators", cosmetic=True)


def is_follower(account_id, user_id):
    return call("GET", f"/accounts/{account_id}/relationships/{user_id}").get("isFollower")


def create_post(idem, **body):
    return call("POST", "/posts", json=body, idem=idem)


def update_post(post_id, **body):
    return call("PUT", f"/posts/{post_id}", json=body)


def delete_post(post_id):
    return call("DELETE", f"/posts/{post_id}")


def register_webhook(url):
    events = ["account.connected", "account.disconnected", "message.received", "message.sent",
              "message.failed", "comment.received", "post.published", "post.failed"]
    return call("POST", "/webhooks", json={"name": "direct", "url": url, "events": events})


def delete_webhook(wid):
    return call("DELETE", f"/webhooks/{wid}")


def gone(p):
    """True when Instagram/Zernio marks a post deleted, archived or hidden."""
    f = lambda k: p.get(k) in (True, "true", 1)
    st = str(p.get("status") or "").lower()
    return f("isDeleted") or f("deleted") or f("archived") or f("isArchived") or f("hidden") or st in ("deleted", "archived", "removed", "hidden")


def content(account_id):
    """All posts of one account for the campaign page: published (incl. outside Zernio), scheduled, trial.
    Row: id (what a comment webhook carries; Zernio id while unpublished), kind post|reel|story, status, title, thumb, url, at."""
    out = []
    for p in call("GET", "/posts", params={"accountId": account_id, "limit": 50}).get("data", []):
        if gone(p):
            continue
        for dest in p.get("platforms") or []:
            if dest.get("accountId") not in (account_id, None):
                continue
            opts = dest.get("platformOptions") or dest.get("platformSpecificData") or {}
            media = p.get("mediaItems") or []
            vid = any((m or {}).get("type") == "video" for m in media)
            story = (opts.get("contentType") == "story")
            pid = dest.get("platformPostId")
            out.append({"id": pid or p.get("id") or "", "kind": "story" if story else "reel" if vid else "post",
                        "trial": bool(opts.get("trialParams")), "status": "published" if pid else ("failed" if p.get("status") == "failed" else "scheduled"),
                        "title": (p.get("content") or "")[:90], "thumb": ((media[0] or {}).get("thumbnailUrl") or (media[0] or {}).get("url") or "") if media else "",
                        "url": dest.get("platformPostUrl") or "", "at": dest.get("publishedAt") or p.get("scheduledFor") or ""})
    try:
        for p in call("GET", f"/accounts/{account_id}/external-posts", params={"limit": 50}).get("data", []):
            if gone(p):
                continue
            pt = (p.get("mediaProductType") or "").upper()
            out.append({"id": p.get("platformPostId") or p.get("id") or "", "kind": "reel" if pt == "REELS" else "story" if pt == "STORY" else "post",
                        "trial": False, "status": "published", "title": (p.get("content") or p.get("caption") or "")[:90],
                        "thumb": p.get("thumbnailUrl") or "", "url": p.get("platformPostUrl") or "", "at": p.get("publishedAt") or ""})
    except ZernioError:
        pass
    seen, uniq = set(), []
    for x in out:
        if x["id"] and x["id"] not in seen:
            seen.add(x["id"])
            uniq.append(x)
    uniq.sort(key=lambda x: x["at"], reverse=True)
    return uniq


def sync_external(account_id):
    """Ask Zernio to fetch the account's native Instagram posts now (it also does so every ~90 min by itself)."""
    return call("POST", "/posts/sync-external", base=V1, json={"accountId": account_id})


def get_post(post_id):
    r = call("GET", f"/posts/{post_id}")
    return r.get("data") or r.get("post") or r


def reconcile(max_age=60):
    """Mirror Zernio's connection state into Account.active (cached: one API call per `max_age` s). Returns {external_id: connected}."""
    from django.core.cache import cache
    got = cache.get("zernio_conn")
    if got is None:
        rows = [a for a in accounts() if a.get("platform") == "instagram" and a.get("id")]
        got = {a["id"]: (a.get("status") or "connected") != "disconnected" and (a.get("platformStatus") or "active") == "active" for a in rows}
        cache.set("zernio_conn", got, max_age)
        from channels_.models import Account
        for a in rows:  # the panel is named after the page: a rename or new picture on Instagram follows within a minute
            name, pic = a.get("username") or "", a.get("profilePicture") or ""
            if name:
                Account.objects.filter(kind="ig", external_id=a["id"]).exclude(username=name).update(username=name)
            if pic.startswith("https://") and len(pic) <= 2000:
                Account.objects.filter(kind="ig", external_id=a["id"]).exclude(avatar=pic).update(avatar=pic)
    from channels_.models import Account
    for ext, ok in got.items():
        Account.objects.filter(kind="ig", external_id=ext).exclude(active=ok).update(active=ok)
    return got
