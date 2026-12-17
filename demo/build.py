"""Renders the whole panel to a static, clickable demo site with FICTIONAL data (a made-up coffee shop).

Runs against a throwaway test database: it never touches a real panel's data.
    docker compose run --rm -T -u root -v "$PWD":/app web python manage.py shell -c "exec(open('demo/build.py').read())"
Writes demo/site/ (html + static + assets). Pages are plain HTML: forms and polling are switched off, links go between pages.
"""
import os
import re
import shutil
from datetime import timedelta

from django.conf import settings
from django.test import Client, override_settings
from django.test.utils import get_runner, setup_test_environment
from django.utils import timezone

ROOT = "/app"
OUT = f"{ROOT}/demo/site"
setup_test_environment()
runner = get_runner(settings)(verbosity=0)
old = runner.setup_databases()
now = timezone.now()
ago = lambda **k: now - timedelta(**k)  # noqa: E731
A = lambda n: f"assets/{n}.jpg"  # noqa: E731


def seed():
    from django.contrib.auth.models import User
    from automation.models import Contact, Inbound, Outbound, Rule, Run
    from channels_.models import Account
    from core import setup as s
    from core.models import Behavior, Notice
    from crm.models import Profile
    from inbox.models import WaMsg
    from insights.models import DaySnap, PostStat
    from publishing.models import ScheduledPost

    s._done = True
    from django.core.management import call_command
    from core.models import Setting
    call_command("studio", "caps", "--image", "on", "--video", "on", "--subs", "on")
    for k, v in (("studio_ai_url", "https://example.com/v1"), ("studio_ai_model", "demo"), ("studio_ai_key", "demo")):
        Setting.objects.update_or_create(key=k, defaults={"value": v})
    me = User.objects.create_superuser("owner", password="Demo-only-1")
    ig = Account.objects.create(kind="ig", external_id="demo-ig", username="narenj.coffee")
    wa = Account.objects.create(kind="wa", external_id="demo-wa", username="قهوه نارنج")
    tg = Account.objects.create(kind="tg", external_id="demo-tg", username="narenj_coffee_bot")
    Behavior.load()
    Notice.objects.create(kind="info", title="به نسخهٔ نمایشی خوش آمدید", body="همهٔ داده‌ها نمونه و ساختگی است.")

    people = [("سارا احمدی", "sara.ahmadi"), ("امیر رضایی", "amir_rzi"), ("نگار کریمی", "negar.k"), ("پویا موسوی", "pouya.m"),
              ("مینا صادقی", "mina.sadeghi"), ("کیان نوری", "kian.noori"), ("هانیه شریفی", "haniyeh.sh"), ("آرش مرادی", "arash.moradi")]
    cs = []
    for i, (n, u) in enumerate(people):
        cs.append(Contact.objects.create(account=ig, external_id=f"c{i}", name=n, username=u, last_inbound=ago(minutes=7 + i * 41)))
    dm = [
        (0, "سلام، قیمت دانهٔ اسپشیالیتی چنده؟", "سلام سارا جان 👋\nلیست قیمت برات ارسال شد. اگه سؤالی بود همین‌جا بپرس."),
        (1, "ارسال به شیراز دارید؟", "سلام امیر! بله، ارسال به همهٔ شهرها داریم. سفارش‌های تا ساعت ۱۴ همان روز ارسال می‌شوند."),
        (2, "تخفیف هفته چیه؟", "سلام نگار! این هفته ۲۰٪ تخفیف روی پکیج هدیه داریم 🎁"),
        (3, "قهوهٔ فرنچ‌پرس می‌خوام، کدوم دانه بهتره؟", ""),
        (4, "سفارشم رو می‌تونم تغییر بدم؟", ""),
    ]
    rule = Rule.objects.create(account=ig, name="قیمت زیر پست", trigger="comment", keywords=["قیمت", "لیست"], hits=214,
                               messages=["سلام {{name}} 👋\n---\nلیست قیمت برات ارسال شد ☕"], public_replies=["دایرکت رو چک کن ✅"],
                               buttons=[{"title": "مشاهدهٔ منو", "url": "https://example.com/menu"}])
    Rule.objects.create(account=ig, name="خوش‌آمد", trigger="welcome", messages=["به قهوهٔ نارنج خوش آمدید ☕\nچطور کمکتون کنیم؟"], hits=96)
    Rule.objects.create(account=ig, name="تخفیف هفته", trigger="dm", keywords=["تخفیف", "کد"], messages=["این هفته ۲۰٪ تخفیف داریم 🎁\nکد: NARENJ20"], hits=61, repeat="daily")
    Rule.objects.create(account=ig, name="پاسخ به استوری", trigger="story_reply", messages=["ممنون که استوری رو دیدی 🧡"], hits=33, active=False)
    for i, text, reply in dm:
        ib = Inbound.objects.create(contact=cs[i], kind="dm", text=text, external_id=f"dm{i}", processed=True)
        Inbound.objects.filter(pk=ib.pk).update(created=ago(minutes=7 + i * 41))
        if reply:
            run = Run.objects.create(rule=rule, contact=cs[i], event_id=f"dm{i}", status="done")
            o = Outbound.objects.create(contact=cs[i], run=run, text=reply, due_at=ago(minutes=6 + i * 41), status="sent", sent_at=ago(minutes=6 + i * 41))
            Outbound.objects.filter(pk=o.pk).update(created=ago(minutes=6 + i * 41))
    for i, text in ((5, "قیمت؟"), (6, "ارسال دارید؟"), (7, "عالیه، سفارش دادم 😍")):
        ib = Inbound.objects.create(contact=cs[i], kind="comment", text=text, comment_id=f"cm{i}", media_id="m1", external_id=f"cm{i}", processed=True)
        Inbound.objects.filter(pk=ib.pk).update(created=ago(hours=2 + i))
        o = Outbound.objects.create(contact=cs[i], action="public_reply", text="دایرکت رو چک کن ✅", comment_id=f"cm{i}", due_at=ago(hours=1 + i), status="sent", sent_at=ago(hours=1 + i))
        Outbound.objects.filter(pk=o.pk).update(created=ago(hours=2 + i))
    for k in range(6):
        Outbound.objects.create(contact=cs[k % 5], text="پیام در صف ارسال", due_at=now + timedelta(minutes=3 + k * 4), status="pending")
    for k in range(26):
        o = Outbound.objects.create(contact=cs[k % 8], text="ارسال شد", due_at=ago(minutes=k * 2), status="sent", sent_at=ago(minutes=k * 2))
        Outbound.objects.filter(pk=o.pk).update(created=ago(minutes=k * 2 + 1))

    stages = ["customer", "interested", "talking", "new", "customer", "lost", "interested", "customer"]
    tags = [["vip"], ["شیراز"], ["تخفیف"], [], ["vip", "همکار"], [], ["بنر"], ["فروشگاهی"]]
    for i, c in enumerate(cs):
        c.phone = f"0912000{i:02d}{i:02d}"[:11]
        c.save(update_fields=["phone"])
        Profile.objects.create(contact=c, stage=stages[i], tags=tags[i], city=["تهران", "شیراز", "اصفهان", "تبریز", "مشهد", "رشت", "تهران", "کرج"][i],
                               note=["سفارش ماهانه، دانهٔ ۱ کیلویی", "", "منتظر کد تخفیف", "", "همکار کافه", "", "", "پکیج هدیه"][i],
                               follow_at=(now + timedelta(days=i + 1)).date() if i % 3 == 0 else None)

    wacs = []
    for i, (n, _) in enumerate(people[:5]):
        wacs.append(Contact.objects.create(account=wa, external_id=f"98912000{i:04d}@s.whatsapp.net", name=n, phone=f"0912000{i:02d}{i:02d}"[:11], last_inbound=ago(minutes=15 + i * 60)))
    wlines = [[("سلام، دانهٔ اتیوپی موجود دارید؟", 0), ("سلام ✋ بله، ۲۵۰ و ۵۰۰ گرمی موجوده.", 1), ("۵۰۰ گرمی لطفاً. ارسال به تبریز چقدر طول می‌کشه؟", 0)],
              [("سلام، سفارشم کی می‌رسه؟", 0), ("سلام. امروز تحویل پست شد، کد رهگیری رو براتون فرستادم 📦", 1)],
              [("ممنون، قهوه عالی بود ☕", 0)], [("می‌خوام پکیج هدیه سفارش بدم", 0), ("حتماً! چه بودجه‌ای مدنظرتونه؟", 1)], [("قیمت عمده؟", 0)]]
    for c, lines in zip(wacs, wlines):
        for j, (t, mine) in enumerate(lines):
            WaMsg.objects.create(contact=c, wa_id=f"{c.pk}-{j}", mine=bool(mine), text=t, at=ago(minutes=int(c.pk) * 3 + (len(lines) - j) * 4), status=3 if mine else 0, via="manual" if mine else "")
    tgc = Contact.objects.create(account=tg, external_id="t1", name="نیما حسینی", username="nima_h", last_inbound=ago(minutes=30))
    ib = Inbound.objects.create(contact=tgc, kind="dm", text="سلام، منوی امروز؟", external_id="tg1", processed=True)
    Inbound.objects.filter(pk=ib.pk).update(created=ago(minutes=30))

    more = ["latte", "beans", "barista", "bag", "pour", "gift", "latte", "beans"]
    caps = ["تازه از برشته‌کاری ☕ #قهوه_تازه", "لاته‌آرت صبح‌گاهی 🧡", "پک هدیه برای عزیزانتان 🎁", "دم‌آوری پورآور؛ طعم میوه‌ای اتیوپی", "دانهٔ اسپشیالیتی، برشتهٔ همین هفته"]
    imgs = ["bag", "latte", "gift", "pour", "beans"]
    kinds = ["post", "reel", "carousel", "reel", "post"]
    for i in range(5):
        PostStat.objects.create(account=ig, ext_id=f"p{i}", kind=kinds[i], published_at=ago(days=i * 3 + 1), caption=caps[i], thumb=A(imgs[i]), url="https://example.com/p",
                                reach=4200 - i * 520, views=6100 - i * 700, likes=380 - i * 41, comments=29 - i * 4, shares=44 - i * 6, saves=96 - i * 12, follows=18 - i * 2,
                                profile_views=210 - i * 20, watch_ms=7400 - i * 600 if kinds[i] == "reel" else 0, skip_rate=31.5 + i * 3 if kinds[i] == "reel" else None, duration_s=24 if kinds[i] == "reel" else 0)
    for i in range(5, 25):
        k = ["post", "reel", "carousel", "reel", "post"][i % 5]
        PostStat.objects.create(account=ig, ext_id=f"p{i}", kind=k, published_at=ago(days=i * 2 + 1), caption=caps[i % 5], thumb=A(imgs[i % 5]), url="https://example.com/p",
                                reach=3000 + (i * 173) % 2400, views=4200 + (i * 211) % 3000, likes=210 + (i * 37) % 260, comments=12 + i % 17, shares=20 + i % 30, saves=50 + (i * 7) % 70,
                                follows=6 + i % 12, profile_views=120 + (i * 9) % 120, watch_ms=6200 + (i * 130) % 2500 if k == "reel" else 0, skip_rate=28 + (i * 3) % 20 if k == "reel" else None, duration_s=22 if k == "reel" else 0)
    Rule.objects.filter(name="قیمت زیر پست").update(media_id="p0")
    for d in range(75):
        DaySnap.objects.create(account=ig, date=(now - timedelta(days=74 - d)).date(), reach=1500 + (d * 37) % 900 + d * 18, views=2200 + (d * 53) % 1100 + d * 24,
                               engagement=120 + (d * 11) % 70 + d, gained=(d * 3) % 9 - 1, followers=7600 + d * 10)
    sch = [("post", "bag", "پکیج جدید دانهٔ اتیوپی ☕", 5), ("story", "latte", "", 9), ("reel", "pour", "آموزش دم‌آوری پورآور 🎬", 28), ("carousel", "gift", "هدیهٔ این هفته 🎁", 52)]
    for ty, img, cap, h in sch:
        sp = ScheduledPost.objects.create(type=ty, caption=cap, media=[f"/media/{img}.jpg"], due_at=now + timedelta(hours=h), trial=(ty == "reel"))
        sp.accounts.set([ig])
    return me


PAGES = [  # (file, url, extra)
    ("login", "/login/", {"anon": True}), ("dashboard", "/", {}), ("rules", "/rules/", {}), ("rule_posts", "/rules/posts/", {}), ("rule_new", "/rules/new/", {}),
    ("queue", "/queue/", {}), ("posts", "/posts/", {}), ("post_new", "/posts/new/", {}),
    ("studio", "/studio/", {}), ("studio_images", "/studio/images/", {}), ("studio_videos", "/studio/videos/", {}),
    ("inbox", "/inbox/", {}), ("inbox_comment", "/inbox/ig/comment/", {}), ("whatsapp", "/whatsapp/", {}), ("telegram", "/telegram/", {}),
    ("customers", "/customers/", {}), ("customers_stats", "/customers/stats/", {}), ("analytics", "/analytics/", {}),
    ("accounts", "/accounts/", {}), ("settings", "/settings/", {}), ("behavior", "/behavior/", {}),
]


def main():
    me = seed()
    from automation.models import Contact, Rule
    from crm.models import Profile
    from insights.models import PostStat
    from publishing.models import ScheduledPost
    ig_c = Contact.objects.filter(account__kind="ig", inbound__kind="dm").first()
    pages = list(PAGES)
    pages += [("rule_edit", f"/rules/{Rule.objects.first().pk}/", {}), ("inbox_chat", f"/inbox/ig/dm/{ig_c.pk}/", {}),
              ("customer", f"/customers/{Profile.objects.first().pk}/", {}), ("analytics_post", f"/analytics/post/{PostStat.objects.first().pk}/", {}),
              ("post_edit", f"/posts/{ScheduledPost.objects.first().pk}/edit/", {}), ("wa_chat", f"/whatsapp/chat/{Contact.objects.filter(account__kind='wa').first().pk}/", {}),
              ("settings_connect", "/settings/?tab=connect", {}), ("settings_admins", "/settings/?tab=admins", {})]
    pages = [(a, b if b.startswith("/") else b, c) for a, b, c in pages]
    c, anon = Client(), Client()
    c.force_login(me)
    url_to_file, html = {}, {}
    from unittest import mock
    from django.core.cache import cache
    cache.set("conn_wa", True, 3600)
    ig_acc = Contact.objects.filter(account__kind="ig").first().account
    feed = [{"id": f"p{i}", "kind": k, "trial": k == "reel" and i % 2 == 0, "status": "published", "title": t, "thumb": A(im), "url": "https://example.com/p", "at": (now - timedelta(days=i * 2 + 1)).isoformat()}
            for i, (k, t, im) in enumerate([("post", "تازه از برشته‌کاری ☕", "bag"), ("reel", "لاته‌آرت صبح‌گاهی 🧡", "latte"), ("carousel", "پک هدیه برای عزیزانتان 🎁", "gift"),
                                              ("reel", "دم‌آوری پورآور", "pour"), ("post", "دانهٔ اسپشیالیتی", "beans"), ("post", "باریستای ما", "barista")])]
    mocks = [mock.patch("channels_.zernio.content", lambda *a, **k: [dict(x) for x in feed]), mock.patch("channels_.whatsapp.status", lambda: {"status": "open"}),
             mock.patch("channels_.whatsapp.qr", lambda: None)]
    for m in mocks:
        m.start()
    data = {}
    for u in (f"/rules/posts/{ig_acc.pk}/data/",):
        data[u] = c.get(u, secure=True, HTTP_HOST="localhost").json()
    with override_settings(ALLOWED_HOSTS=["*"], SECURE_SSL_REDIRECT=False):
        for name, url, ex in pages:
            r = (anon if ex.get("anon") else c).get(url, secure=True, follow=True)
            print(name, url, r.status_code)
            if r.status_code != 200:
                continue
            html[name] = r.content.decode()
            url_to_file[url.split("?")[0] if "?" not in url else url] = name
    for m in mocks:
        m.stop()
    import json
    SHIM = ("<script>(function(){var D=" + json.dumps(data, ensure_ascii=False) + ",f=window.fetch;window.fetch=function(u,o){var k=String(u).split('?')[0];"
            "if(D[k])return Promise.resolve(new Response(JSON.stringify(D[k]),{headers:{'Content-Type':'application/json'}}));"
            "if(String(u).charAt(0)==='/')return Promise.resolve(new Response('{}',{headers:{'Content-Type':'application/json'}}));return f.apply(this,arguments)}})()</script>")
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    shutil.copytree(f"{ROOT}/static", f"{OUT}/static")
    shutil.copytree(f"{ROOT}/demo/assets", f"{OUT}/assets")
    for f in os.listdir(f"{OUT}/static/js/studio"):
        pass
    # nav targets: the app's own urls -> demo files; /media/x.jpg -> assets
    first = {u: n for u, n in ((u, n) for u, n in url_to_file.items())}
    LOAD_CLIP = ("<script>addEventListener('load',function(){fetch('assets/sample.mp4').then(function(r){return r.blob()}).then(function(b){var d=new DataTransfer();"
                 "d.items.add(new File([b],'narenj-reel.mp4',{type:'video/mp4'}));var i=document.getElementById('pick');i.files=d.files;i.dispatchEvent(new Event('change',{bubbles:true}))})})</script>")
    LOAD_TPL = ("<script>addEventListener('load',function(){setTimeout(function(){var b=document.querySelector('#tpls .tpl');if(b){window.confirm=function(){return true};b.click()}},500)})</script>")
    BANNER = ('<style>#demo-bar{position:fixed;inset:auto auto 10px 10px;z-index:99999;background:#1f1633;color:#fff;font:600 11px Vazirmatn,sans-serif;'
              'padding:5px 12px;border-radius:999px;opacity:.85;pointer-events:none}@media(max-width:760px){#demo-bar{display:none}}</style>'
              '<div id="demo-bar" dir="rtl">نسخهٔ نمایشی · داده‌ها ساختگی است</div>')
    for name, h in html.items():
        h = re.sub(r"<script>\(function\(\)\{try\{var L=localStorage.*?</script>", "", h, count=1, flags=re.S)       # idle-logout guard: not needed offline
        h = re.sub(r'<script src="/static/js/htmx\.min\.js"[^>]*></script>', "", h)
        h = re.sub(r'\shx-(get|post|trigger|swap|headers|target|vals)=("[^"]*"|\'[^\']*\')', "", h)
        h = h.replace('"/static/', '"static/').replace("'/static/", "'static/").replace("url(/static/", "url(static/")

        def link(m):
            u = m.group(2)
            path = u.split("#")[0]
            for cand in (path, path.split("?")[0]):
                if cand in first:
                    return f'{m.group(1)}"{first[cand]}.html"'
            if path.startswith("/media/"):
                return f'{m.group(1)}"assets/{os.path.basename(path)}"'
            return f'{m.group(1)}"#"' if m.group(1).startswith("href") else m.group(0)
        h = re.sub(r'(href=|src=)"(/[^"]*)"', link, h)
        h = re.sub(r'(<form\b)', r'\1 onsubmit="return false"', h)
        h = h.replace("<head>", "<head>" + SHIM, 1)
        if name == "studio":    # open a sample clip so the editor shows its real face (a visitor can still pick their own)
            h = h.replace("</body>", LOAD_CLIP + "</body>")
        if name == "studio_images":
            h = h.replace("</body>", LOAD_TPL + "</body>")
        h = h.replace("<head>", "<head>", 1).replace("</body>", BANNER + "</body>")
        open(f"{OUT}/{name}.html", "w", encoding="utf-8").write(h)
    shutil.copy(f"{OUT}/dashboard.html", f"{OUT}/index.html")
    print("pages", len(html), "->", OUT)


try:
    main()
finally:
    runner.teardown_databases(old)
