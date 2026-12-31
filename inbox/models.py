from django.db import models


class ReadMark(models.Model):
    """When the operator last opened a conversation, per tab (direct / story / comment). Unread = newer inbound message than this."""
    contact = models.ForeignKey("automation.Contact", on_delete=models.CASCADE, related_name="read_marks")
    tab = models.CharField(max_length=8)
    at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["contact", "tab"], name="readmark_once")]


class WaMsg(models.Model):
    """Exact mirror of the WhatsApp chat (both directions, incl. messages typed on the phone). Unique per WhatsApp message id."""
    contact = models.ForeignKey("automation.Contact", on_delete=models.CASCADE, related_name="wamsgs")
    wa_id = models.CharField(max_length=64, unique=True)
    mine = models.BooleanField(default=False)
    kind = models.CharField(max_length=8, default="text")
    text = models.TextField(blank=True)
    at = models.DateTimeField(db_index=True)
    status = models.PositiveSmallIntegerField(default=0)  # own messages: 1 sent, 2 delivered, 3 read
    via = models.CharField(max_length=8, blank=True)  # own messages: bot | manual | phone
    edited = models.BooleanField(default=False)
    deleted = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["contact", "at"])]
        ordering = ["at", "id"]


class ReadyFile(models.Model):
    """A prepared voice / photo / PDF. path is relative to the media folder; for voice it is the stem of the .m4a + .ogg pair."""
    KINDS = [("voice", "ویس"), ("image", "عکس"), ("pdf", "PDF")]
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=8, choices=KINDS)
    path = models.CharField(max_length=80, unique=True)
    size = models.PositiveIntegerField(default=0)
    meta = models.JSONField(default=dict, blank=True)  # voice: {s}; image: {w, h, thumb}
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def url(self):
        return "/media/" + self.path + (".m4a" if self.kind == "voice" else "")

    def as_dict(self):
        return {"id": self.pk, "name": self.name, "kind": self.kind, "url": self.url(), "s": self.meta.get("s", 0)}

    def item(self):
        """The queue entry that sends this file as its own message."""
        if self.kind == "voice":
            return {"action": "voice", "text": "", "extra": {"voice": self.path, "fid": self.pk}}
        return {"action": "file", "text": "", "extra": {"path": self.path, "kind": self.kind, "name": self.name, "fid": self.pk, "meta": self.meta}}
