from collections import Counter
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from automation import engine
from automation.models import Backlog, Rule, Run
from channels_ import zernio


class Command(BaseCommand):
    help = "Queue the comments of a campaign's post that nobody answered (safe to re-run; one row per person)"

    def add_arguments(self, p):
        p.add_argument("rule", type=int)
        p.add_argument("--dry-run", action="store_true")

    def handle(self, *a, rule, dry_run=False, **kw):
        r = Rule.objects.select_related("account").filter(pk=rule).first()
        if not r or "comment" not in r.triggers() or not r.media_id or not r.keywords or r.require_follow:
            raise CommandError("needs a comment campaign with a post and keywords, without the follow condition")
        ext, people, n = r.account.external_id, {}, Counter()
        for c in zernio.pages("/comments", accountId=ext, postId=r.media_id, limit=50):
            f = c.get("from") or {}
            n["comments"] += 1
            if f.get("isOwner") or not f.get("id") or not engine.matches(r, c.get("message")):
                continue
            p = people.setdefault(f["id"], {"name": f.get("username") or "", "answered": False, "at": None})
            p["answered"] |= any((x.get("from") or {}).get("isOwner") for x in c.get("replies") or [])
            at = datetime.fromisoformat(c["createdTime"].replace("Z", "+00:00"))
            if not p["at"] or at > p["at"]:
                p.update(at=at, cid=c["id"])
        n["people"] = len(people)
        ran = set(Run.objects.filter(rule__account=r.account).values_list("contact__external_id", flat=True))
        left = {u: p for u, p in people.items() if not p["answered"] and u not in ran}
        by_name = {p["name"]: u for u, p in left.items() if p["name"]}
        for cv in list(zernio.pages("/conversations", accountId=ext, limit=50)):   # staff may have answered by hand
            u = by_name.get(cv.get("participantUsername")) or (cv.get("participantId") if cv.get("participantId") in left else None)
            if u in left and any(m.get("direction") == "outgoing" for m in zernio.pages(f"/conversations/{cv['id']}/messages", most=1, limit=20)):
                del left[u]
                n["answered in DM"] += 1
        n["to queue"] = len(left)
        if not dry_run:
            Backlog.objects.bulk_create([Backlog(rule=r, user_id=u, username=p["name"][:120], comment_id=p["cid"], commented_at=p["at"])
                                         for u, p in left.items() if len(p["cid"]) <= 64], ignore_conflicts=True)
        self.stdout.write(str(dict(n)))
