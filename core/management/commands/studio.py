"""The bridge for the server's Hermes agent (host side: `direct-panel studio ...`). Hermes makes images/videos with its own models.

  studio caps --image on --video off   what this server's Hermes can make (also marks Hermes alive)
  studio pending                       waiting ids, one per line, or "none" (cheap: use as a Hermes cron monitor script)
  studio next                          take the oldest request -> JSON {id, kind, prompt, ar, seconds, image}; {} when empty
  studio done <id> < file              hand the finished png/jpg/webp or mp4 back (read from stdin)
  studio fail <id> "short reason"      give up on a request; the user sees the reason
  studio status                        caps, alive, queue size
"""
import json
import sys
from django.core.management.base import BaseCommand, CommandError
from core import studio_ai
from core.models import Setting


class Command(BaseCommand):
    help = "Studio queue bridge for the server's Hermes agent"

    def add_arguments(self, p):
        p.add_argument("action", choices=["caps", "pending", "next", "done", "fail", "status"])
        p.add_argument("id", nargs="?")
        p.add_argument("message", nargs="?")
        p.add_argument("--image", choices=["on", "off"])
        p.add_argument("--video", choices=["on", "off"])

    def handle(self, action, id=None, message=None, image=None, video=None, **kw):
        out = self.stdout.write
        if action in ("caps", "pending", "next"):
            studio_ai.hermes_seen()
        if action == "caps":
            if image is None and video is None:
                raise CommandError("give --image on|off and/or --video on|off")
            try:
                cur = json.loads(Setting.get("studio_hermes_caps") or "{}")
            except ValueError:
                cur = {}
            for k, v in (("image", image), ("video", video)):
                if v is not None:
                    cur[k] = v == "on"
            Setting.put("studio_hermes_caps", json.dumps(cur))
            out(json.dumps(cur))
        elif action == "pending":
            out("\n".join(studio_ai.pending()) or "none")
        elif action == "next":
            out(json.dumps(studio_ai.take() or {}, ensure_ascii=False))
        elif action == "status":
            out(json.dumps({"caps": studio_ai.caps(), "alive": studio_ai.hermes_alive(), "waiting": len(studio_ai.pending())}))
        else:
            if not id:
                raise CommandError("id required")
            try:
                if action == "done":
                    data = sys.stdin.buffer.read(studio_ai.VID_MAX + 1)
                    out("saved " + studio_ai.finish(id, data))
                else:
                    studio_ai.fail(id, message)
                    out("failed")
            except ValueError as e:
                raise CommandError(str(e))
