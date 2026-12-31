import os
import uuid
from django.db import models


def _voice_path(_inst, name):
    return f"voice/{uuid.uuid4().hex}.src"


class Rule(models.Model):
    TRIGGERS = [("dm", "کلمه در پیام"), ("welcome", "اولین پیام"), ("comment", "کامنت پست"),
                ("live", "کامنت لایو"), ("story_reply", "ریپلای استوری"), ("story_mention", "منشن استوری"),
                ("default", "پیام نامفهوم")]
    MATCH = [("contains", "شامل کلمه"), ("word", "کلمهٔ کامل"), ("exact", "دقیقاً همین")]
    REPEAT = [("once", "یک‌بار برای هر نفر"), ("daily", "روزی یک‌بار"), ("always", "هر بار")]
    account = models.ForeignKey("channels_.Account", on_delete=models.CASCADE, verbose_name="اکانت")
    name = models.CharField("نام", max_length=80)
    trigger = models.CharField("نوع", max_length=14, choices=TRIGGERS, default="dm")
    also = models.JSONField(default=list, blank=True)  # more triggers answered by the same campaign (comment + story + direct)
    match = models.CharField("تطبیق", max_length=8, choices=MATCH, default="contains")
    keywords = models.JSONField(default=list, blank=True)
    exclude = models.JSONField(default=list, blank=True)
    media_id = models.CharField("فقط برای پست (شناسه)", max_length=64, blank=True)
    public_replies = models.JSONField(default=list, blank=True)
    messages = models.JSONField(default=list)
    attachment_url = models.URLField("پیوست (لینک فایل)", blank=True)
    buttons = models.JSONField(default=list, blank=True)
    flow = models.JSONField(default=dict, blank=True)  # {button title: {text, buttons}} multi-step funnel
    voice = models.FileField("پیام صوتی", upload_to=_voice_path, blank=True)
    voice_s = models.PositiveSmallIntegerField(default=0)
    files = models.JSONField(default=list, blank=True)  # WhatsApp/Telegram templates: ids of inbox.ReadyFile, sent after the text
    resume_at = models.DateTimeField(null=True, blank=True)  # timer: while off, the campaign turns itself on at this moment
    reminders = models.JSONField(default=list, blank=True)  # <=5 texts: sent once when someone triggers it again
    require_follow = models.BooleanField("فقط برای فالوورها", default=False)
    follow_gate = models.JSONField(default=dict, blank=True)  # {ask:[<=5], again:[<=5], profile:str, i_followed:str, verified:bool}
    repeat = models.CharField("تکرار", max_length=6, choices=REPEAT, default="once")
    instant = models.BooleanField("فوری (بدون تأخیر انسانی)", default=False)
    active = models.BooleanField("فعال", default=True)
    hits = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def triggers(self):
        return [self.trigger, *self.also]

    def trigger_labels(self):
        return [dict(self.TRIGGERS).get(t, t) for t in self.triggers()]

    @staticmethod
    def having(ts):
        q = models.Q(trigger__in=ts)
        for t in ts:
            q |= models.Q(also__contains=[t])
        return q

    @staticmethod
    def wake():
        """Timer ended -> campaign turns itself on again. Called before rules are read."""
        from django.utils import timezone
        Rule.objects.filter(active=False, resume_at__isnull=False, resume_at__lte=timezone.now()).update(active=True, resume_at=None)

    def voice_stem(self):
        return os.path.splitext(self.voice.name)[0] if self.voice else ""


class Contact(models.Model):
    account = models.ForeignKey("channels_.Account", on_delete=models.CASCADE, related_name="contacts")
    external_id = models.CharField(max_length=64)
    conversation_id = models.CharField(max_length=64, blank=True)
    name = models.CharField(max_length=120, blank=True)
    username = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    last_inbound = models.DateTimeField(null=True, blank=True)
    human = models.BooleanField(default=False)  # bot silent for this contact
    opted_out = models.BooleanField(default=False)
    state = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("account", "external_id")]
        ordering = ["-last_inbound"]

    def label(self):
        return self.username or self.name or self.phone or self.external_id

    def chat_url(self):
        return {"wa": f"/whatsapp/chat/{self.pk}/", "tg": f"/telegram/chat/{self.pk}/"}.get(self.account.kind, f"/inbox/ig/dm/{self.pk}/")


class Inbound(models.Model):
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="inbound")
    kind = models.CharField(max_length=14)  # dm|comment|live|story_reply|story_mention
    text = models.TextField(blank=True)
    comment_id = models.CharField(max_length=64, blank=True)
    media_id = models.CharField(max_length=64, blank=True)
    wa_msg_id = models.CharField(max_length=64, blank=True)
    external_id = models.CharField(max_length=160, unique=True)
    processed = models.BooleanField(default=False, db_index=True)
    created = models.DateTimeField(auto_now_add=True)


class Run(models.Model):
    rule = models.ForeignKey(Rule, on_delete=models.CASCADE)
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE)
    event_id = models.CharField(max_length=160)
    status = models.CharField(max_length=8, default="queued")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["rule", "event_id"], name="run_once_per_event")]


class Outbound(models.Model):
    STATUS = [("pending", "در صف"), ("held", "نگه‌داشته"), ("sending", "در حال ارسال"), ("sent", "ارسال شد"), ("failed", "خطا"),
              ("expired", "منقضی"), ("cancelled", "لغو")]
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="outbound")
    run = models.ForeignKey(Run, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=14, default="dm")  # dm | private_reply | public_reply | voice | file
    text = models.TextField(blank=True)
    comment_id = models.CharField(max_length=64, blank=True)
    extra = models.JSONField(default=dict, blank=True)
    manual = models.BooleanField(default=False)
    due_at = models.DateTimeField(db_index=True)
    typing_at = models.DateTimeField(null=True, blank=True)
    typed = models.BooleanField(default=False)
    deadline = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="pending", db_index=True)
    seq = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at", "seq"]

    def shown(self):
        """What the panel displays for this row; a file has no text of its own."""
        if self.text or self.action not in ("voice", "file"):
            return self.text
        if self.action == "voice":
            return "پیام صوتی"
        return ("عکس: " if self.extra.get("kind") == "image" else "PDF: ") + str(self.extra.get("name", ""))


class Backlog(models.Model):
    """An old comment still waiting for an answer (see automation/backlog.py)."""
    rule = models.ForeignKey(Rule, on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64)
    username = models.CharField(max_length=120, blank=True)
    comment_id = models.CharField(max_length=64)
    commented_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=8, default="queued", db_index=True)  # queued | dm | public | skipped
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["rule", "user_id"], name="backlog_once_per_person")]


class SeenEvent(models.Model):
    id = models.CharField(max_length=160, primary_key=True)
    created = models.DateTimeField(auto_now_add=True)

