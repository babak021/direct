"""Login brute-force lockout: 5 failures per IP+username -> 15 min lock (DB cache, no extra deps)."""
from django.contrib.auth import views as auth
from django.core.cache import cache
from django.http import HttpResponse

MAX_FAILS, LOCK_S = 5, 15 * 60
USER_MAX = 50   # per username from ANY address: high, so a stranger cannot lock the owner out by guessing their name


def _ip(request):
    # Caddy is the only proxy; it sets X-Forwarded-For with the real client first
    return (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR", "")).split(",")[0].strip()


class ThrottledLogin(auth.LoginView):
    redirect_authenticated_user = True

    def _keys(self):
        ip = _ip(self.request)
        user = (self.request.POST.get("username") or "").replace("\x00", "").lower()[:64]
        return f"lf:ip:{ip}", f"lf:iu:{ip}:{user}", f"lf:u:{user}"

    def post(self, request, *a, **kw):
        k_ip, k_iu, k_u = self._keys()
        if (cache.get(k_ip) or 0) >= MAX_FAILS * 4 or (cache.get(k_iu) or 0) >= MAX_FAILS or (cache.get(k_u) or 0) >= USER_MAX:
            from core.models import SecurityEvent
            SecurityEvent.log("lockout", request, user=(request.POST.get("username") or "")[:64])
            return HttpResponse("تعداد تلاش‌های ناموفق زیاد است. ۱۵ دقیقه دیگر دوباره امتحان کنید.", status=429)
        return super().post(request, *a, **kw)

    def form_invalid(self, form):
        from core.models import SecurityEvent
        SecurityEvent.log("login_fail", self.request, user=(self.request.POST.get("username") or "")[:64])
        for k in self._keys():
            cache.set(k, (cache.get(k) or 0) + 1, LOCK_S)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete_many(list(self._keys()))
        r = super().form_valid(form)
        from core.models import SecurityEvent
        SecurityEvent.log("login_ok", self.request)
        return r


def back(request, default):
    """Redirect target from a form's `next`: only same-site paths, never another host (open redirect)."""
    from django.shortcuts import redirect
    from django.utils.http import url_has_allowed_host_and_scheme
    nxt = request.POST.get("next") or ""
    ok = nxt.startswith("/") and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return redirect(nxt if ok else default)


def to_int(v, default=None, hi=2_000_000_000):
    """Safe int for ids taken from the URL: ASCII/Persian digits only, bounded so it cannot overflow a database integer."""
    v = str(v or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    return int(v) if v.isascii() and v.isdigit() and int(v) <= hi else default


class NullByteGuard:
    """PostgreSQL text columns reject NUL (0x00); one in a search box or hand-made form would be a 500. Answer 400 instead."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Django parses an upload before the login check runs: a stranger must not make the server write it to disk
        if request.content_type == "multipart/form-data" and to_int(request.META.get("CONTENT_LENGTH"), 0) > 1_000_000 and not request.user.is_authenticated:
            return HttpResponse("Login required", status=403, content_type="text/plain")
        # POST is parsed here only for url-encoded forms: touching request.POST on multipart would read a whole upload before login
        # multipart only for a signed-in user (this middleware runs after auth); hooks are JSON and the login form is url-encoded
        form = request.method == "POST" and (request.content_type == "application/x-www-form-urlencoded"
                                             or (request.content_type == "multipart/form-data" and request.user.is_authenticated))
        srcs = [request.GET] + ([request.POST] if form else [])
        if any("\x00" in v for src in srcs for vals in src.lists() for v in (vals[0], *vals[1])):
            return HttpResponse("Bad request", status=400, content_type="text/plain")
        return self.get_response(request)
