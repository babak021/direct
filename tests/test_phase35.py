"""Ready files + voice without text: templates, campaigns, manual replies."""
import json
import os
import subprocess
import tempfile
from unittest import mock
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from automation.handlers import pace, think
from automation.models import Contact, Inbound, Outbound, Rule
from channels_.models import Account
from inbox.models import ReadyFile


def clip(*args, ext):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "x" + ext)
        subprocess.run(["ffmpeg", "-loglevel", "error", *args, p], check=True)
        with open(p, "rb") as f:
            return f.read()


class ReadyFiles(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.wav = clip("-f", "lavfi", "-i", "sine=d=1", ext=".wav")
        cls.png = clip("-f", "lavfi", "-i", "color=c=red:s=80x40", "-frames:v", "1", ext=".png")

    def setUp(self):
        cache.clear()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        s = self.settings(MEDIA_ROOT=self.dir.name)
        s.enable()
        self.addCleanup(s.disable)
        User.objects.create_user("a", "", "p")
        self.client.login(username="a", password="p")
        self.wa = Account.objects.create(kind="wa", external_id="w", username="98912")
        self.tg = Account.objects.create(kind="tg", external_id="1", username="bot")
        self.ig = Account.objects.create(kind="ig", external_id="I", username="shop")

    def up(self, data, name):
        return self.client.post("/files/upload/", {"file": SimpleUploadedFile(name, data)})

    def three(self):
        for data, name in ((self.wav, "ویس.wav"), (self.png, "کاتالوگ.png"), (b"%PDF-1.4 x", "لیست قیمت.pdf")):
            self.assertEqual(self.up(data, name).status_code, 200)
        return [ReadyFile.objects.get(kind=k) for k in ("voice", "image", "pdf")]

    def contact(self, acc, **kw):
        return Contact.objects.create(account=acc, external_id="98935@s", last_inbound=timezone.now(), **kw)

    def send(self):
        Outbound.objects.update(due_at=timezone.now(), typed=True)
        for _ in range(6):
            Account.objects.update(last_send_at=None)
            pace({})

    def test_upload_is_checked_by_content(self):
        v, i, p = self.three()
        self.assertEqual((v.meta["s"], i.meta["w"], i.meta["h"], p.name), (1, 80, 40, "لیست قیمت"))
        self.assertTrue(i.meta["thumb"])
        for x in (v.path + ".m4a", v.path + ".ogg", i.path, p.path):
            self.assertTrue(os.path.exists(os.path.join(self.dir.name, x)), x)
        before = sum(len(f) for _, _, f in os.walk(self.dir.name))
        for data, name in ((b"<html>hi</html>", "a.pdf"), (b"\x89PNG broken", "a.png"), (b"MZ" * 50, "a.jpg"), (b"%PDF-" + b"0" * (15 * 1024 * 1024), "big.pdf")):
            r = self.up(data, name)
            self.assertEqual(r.status_code, 400, name)
            self.assertTrue(r.json()["error"])
        self.assertEqual((ReadyFile.objects.count(), sum(len(f) for _, _, f in os.walk(self.dir.name))), (3, before))
        self.client.logout()
        self.assertEqual(self.up(self.png, "x.png").status_code, 302)

    def test_template_of_files_only_reaches_whatsapp_and_telegram(self):
        ids = [f.pk for f in self.three()]
        for acc, base in ((self.wa, "whatsapp"), (self.tg, "telegram")):
            self.client.post(f"/{base}/templates/new/", {"name": "f" + acc.kind, "trigger": "welcome", "messages_t": "", "files_j": json.dumps(ids), "active": "on"})
            r = Rule.objects.get(name="f" + acc.kind)
            self.assertEqual((r.messages, r.files), ([], ids))
            h = self.client.get(f"/{base}/templates/{r.pk}/").content.decode()
            self.assertEqual(json.loads(h.split('id="tplData" type="application/json">')[1].split("</script>")[0])["sel"], ids)
            c = self.contact(acc)
            Inbound.objects.create(contact=c, text="سلام", external_id="e" + acc.kind)
            think({"contact": c.pk})
        with mock.patch("channels_.whatsapp._req", return_value={"id": "W"}) as w, mock.patch("channels_.telegram.api"), \
                mock.patch("channels_.telegram.requests.post", return_value=mock.Mock(json=lambda: {"ok": True, "result": {}})) as t, mock.patch.object(Account, "token", return_value="T"):
            self.send()
        self.assertFalse(Outbound.objects.exclude(status="sent").exists(), list(Outbound.objects.values_list("status", "error")))
        calls = [c for c in w.call_args_list if c.args[1].startswith("/send")]
        self.assertEqual([c.args[1] for c in calls], ["/send-voice", "/send-file", "/send-file"])
        self.assertEqual([(c.kwargs["json"]["kind"], c.kwargs["json"]["name"]) for c in calls[1:]], [("image", "کاتالوگ"), ("pdf", "لیست قیمت")])
        self.assertEqual([c.args[0].rsplit("/", 1)[1] for c in t.call_args_list], ["sendVoice", "sendPhoto", "sendDocument"])
        self.assertEqual(t.call_args_list[2].kwargs["files"]["document"][0], "لیست قیمت.pdf")

    def test_text_comes_before_files_and_buttons_stay_on_the_text(self):
        ids = [f.pk for f in self.three()]
        Rule.objects.create(account=self.tg, name="t", trigger="welcome", messages=["یک\n---\nدو"], files=ids, buttons=[{"title": "b", "payload": "b"}])
        c = self.contact(self.tg)
        Inbound.objects.create(contact=c, text="سلام", external_id="e")
        think({"contact": c.pk})
        rows = list(Outbound.objects.order_by("seq"))
        self.assertEqual([(o.action, o.text, "buttons" in o.extra) for o in rows], [("dm", "یک", False), ("dm", "دو", True), ("voice", "", False), ("file", "", False), ("file", "", False)])
        self.assertEqual([o.shown() for o in rows[2:]], ["پیام صوتی", "عکس: کاتالوگ", "PDF: لیست قیمت"])

    def test_template_needs_something_to_send(self):
        ids = [f.pk for f in self.three()]
        new = "/telegram/templates/new/"
        self.client.post(new, {"name": "x", "trigger": "welcome", "messages_t": "", "files_j": "[]"})
        self.client.post(new, {"name": "x", "trigger": "welcome", "messages_t": "", "files_j": "[999]"})
        self.client.post(new, {"name": "x", "trigger": "welcome", "messages_t": "", "files_j": '{"a":1}'})
        self.client.post(new, {"name": "x", "trigger": "welcome", "messages_t": "", "files_j": json.dumps(ids), "buttons_j": '[{"title":"b"}]'})
        self.assertFalse(Rule.objects.exists())

    def test_manual_reply_with_files(self):
        ids = [f.pk for f in self.three()]
        c = self.contact(self.wa)
        self.assertIn('id="ixClip"', self.client.get(f"/whatsapp/chat/{c.pk}/").content.decode())
        self.client.post(f"/whatsapp/chat/{c.pk}/", {"act": "reply", "text": "بفرمایید", "file": [ids[2], ids[0]]})
        self.client.post(f"/whatsapp/chat/{c.pk}/", {"act": "reply", "text": "", "file": [ids[1]]})
        self.client.post(f"/whatsapp/chat/{c.pk}/", {"act": "reply", "text": "", "file": ["999", "x"]})
        self.assertEqual([(o.action, o.manual) for o in Outbound.objects.order_by("id")], [("dm", True), ("file", True), ("voice", True), ("file", True)])
        self.assertIn("PDF: لیست قیمت", self.client.get(f"/whatsapp/chat/{c.pk}/messages/").content.decode())
        self.assertEqual(self.client.get("/queue/").status_code, 200)

    def test_manual_files_in_instagram_direct_are_public_links(self):
        ids = [f.pk for f in self.three()]
        c = self.contact(self.ig, conversation_id="C")
        self.client.post(f"/inbox/ig/dm/{c.pk}/", {"act": "reply", "text": "", "file": ids})
        with mock.patch("channels_.zernio.call", return_value={}) as z:
            self.send()
        got = [x.kwargs["json"] for x in z.call_args_list if x.args[1] == "/messages"]
        self.assertEqual([x["attachmentType"] for x in got], ["audio", "image", "file"])
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "Caddyfile")) as f:
            import re
            rx = re.search(r"@pubmedia path_regexp (\S+)", f.read()).group(1)
        for x in got:
            self.assertRegex("/media/" + x["attachmentUrl"].split("/media/")[1], rx)

    def test_file_in_use_cannot_be_deleted(self):
        v, i, p = self.three()
        r = Rule.objects.create(account=self.wa, name="قالب", trigger="welcome", messages=[], files=[v.pk])
        self.client.post("/whatsapp/files/", {"act": "delete", "id": v.pk})
        self.assertTrue(ReadyFile.objects.filter(pk=v.pk).exists())
        r.delete()
        self.client.post("/telegram/files/", {"act": "delete", "id": v.pk})
        self.assertFalse(ReadyFile.objects.filter(pk=v.pk).exists())
        self.assertEqual(os.listdir(os.path.join(self.dir.name, "voice")), [])
        self.client.post("/whatsapp/files/", {"act": "rename", "id": p.pk, "name": "تعرفه"})
        p.refresh_from_db()
        self.assertEqual(p.name, "تعرفه")
        self.assertIn("تعرفه", self.client.get("/telegram/files/").content.decode())

    def test_missing_file_fails_once_with_a_clear_message(self):
        _, i, _ = self.three()
        c = self.contact(self.wa)
        self.client.post(f"/whatsapp/chat/{c.pk}/", {"act": "reply", "text": "", "file": [i.pk]})
        os.remove(os.path.join(self.dir.name, i.path))
        self.send()
        o = Outbound.objects.get()
        self.assertEqual((o.status, o.error), ("failed", "این فایل دیگر روی سرور نیست"))

    # ---- campaigns: voice and text are independent
    def campaign(self, pk=None, **kw):
        d = {"name": "c", "account": self.ig.pk, "ctype": ["direct"], "trigger": "dm", "keywords_t": "قیمت", "messages_t": "", "active": "on", **kw}
        return self.client.post(f"/rules/{pk}/" if pk else "/rules/new/", d)

    def test_campaign_with_voice_only(self):
        self.campaign()
        self.assertFalse(Rule.objects.exists())   # neither text nor voice
        self.campaign(voice=SimpleUploadedFile("v.wav", self.wav), buttons_t="a | https://x.ir")
        self.assertFalse(Rule.objects.exists())   # a button needs a text
        self.campaign(voice=SimpleUploadedFile("v.wav", self.wav))
        r = Rule.objects.get()
        self.assertEqual((r.messages, r.voice_s), ([], 1))
        self.assertIn('"messages": []', self.client.get(f"/rules/{r.pk}/").content.decode())   # reopened: suggestions must not come back
        c = self.contact(self.ig, conversation_id="C")
        Inbound.objects.create(contact=c, text="قیمت", kind="dm", external_id="e")
        think({"contact": c.pk})
        self.assertEqual([o.action for o in Outbound.objects.all()], ["voice"])
        self.campaign(r.pk, voice_del="on")
        self.assertTrue(Rule.objects.get().voice)   # nothing would be left to send: refused
        self.campaign(r.pk, voice_del="on", messages_t="متن")
        r = Rule.objects.get()
        self.assertEqual((r.messages, bool(r.voice), r.voice_s), (["متن"], False, 0))

    def test_text_and_voice_go_out_together(self):
        self.campaign(voice=SimpleUploadedFile("v.wav", self.wav), messages_t="سلام")
        c = self.contact(self.ig, conversation_id="C")
        Inbound.objects.create(contact=c, text="قیمت", kind="dm", external_id="e")
        think({"contact": c.pk})
        Outbound.objects.update(due_at=timezone.now(), typed=True)
        with mock.patch("channels_.zernio.call", return_value={}):
            pace({})   # one tick sends both
        self.assertEqual(list(Outbound.objects.order_by("seq").values_list("action", "status")), [("dm", "sent"), ("voice", "sent")])

    def test_voice_only_answer_to_a_comment(self):
        r = Rule.objects.create(account=self.ig, name="c", trigger="comment", messages=[], voice="voice/abc.src", voice_s=1)
        for ext, conv in (("new", ""), ("open", "C")):
            c = Contact.objects.create(account=self.ig, external_id=ext, conversation_id=conv, last_inbound=timezone.now() if conv else None)
            Inbound.objects.create(contact=c, kind="comment", text="x", comment_id="k" + ext, external_id=ext)
            think({"contact": c.pk})
            c.refresh_from_db()
            got = [(o.action, bool(o.text)) for o in c.outbound.all()]
            if conv:
                self.assertEqual(got, [("voice", False)])
            else:   # Instagram: the first message to a stranger must be text; the voice follows their answer
                self.assertEqual((got, c.state["voice_rule"]), ([("private_reply", True)], r.pk))
                c.conversation_id = "N"
                c.save()
                Inbound.objects.create(contact=c, kind="dm", text="سلام", external_id="back")
                think({"contact": c.pk})
                self.assertEqual(c.outbound.order_by("-id").first().action, "voice")

    def test_export_and_import_keep_voice_only_campaigns(self):
        from core import portable
        self.campaign(voice=SimpleUploadedFile("v.wav", self.wav))
        ids = [f.pk for f in self.three()]
        Rule.objects.create(account=self.wa, name="t", trigger="welcome", messages=[], files=ids)
        data = json.loads(json.dumps(portable.export(list(Rule.objects.all()))))
        Rule.objects.all().delete()
        res = portable.import_rules(data, active=True)
        self.assertEqual((res["added"], res["skipped"]), (2, []))
        r = Rule.objects.get(name="c")
        self.assertEqual((r.messages, bool(r.voice), r.active), ([], True, True))
        self.assertFalse(Rule.objects.get(name="t").active)   # its files stay behind, so there is nothing to send yet

    def test_template_comes_back_only_for_its_keyword(self):
        from core.models import Setting
        from jobs.models import Job
        for n, mode in enumerate(("template", "ai")):
            Setting.put("mode_wa", mode)
            Outbound.objects.all().delete()
            c = Contact.objects.create(account=self.wa, external_id=f"{mode}@s", last_inbound=timezone.now())
            for i in range(3):   # the word inside a sentence: once, also after the template was deleted and made again
                if i != 1:
                    Rule.objects.filter(name="قیمت").delete()
                    Rule.objects.create(account=self.wa, name="قیمت", trigger="dm", keywords=["قیمت"], messages=["لیست"])
                Contact.objects.filter(pk=c.pk).update(human=False)   # the operator switched the bot on again
                Inbound.objects.create(contact=c, text="سلام قیمت چنده", external_id=f"r{n}{i}")
                think({"contact": c.pk})
            self.assertEqual(list(c.outbound.values_list("text", flat=True)), ["لیست"], mode)
            Inbound.objects.create(contact=c, text="قیمت", external_id=f"k{n}")
            think({"contact": c.pk})
            self.assertEqual(list(c.outbound.values_list("text", flat=True)), ["لیست"] * 2, mode)
        self.assertEqual(Job.objects.filter(kind="ai").count(), 2)
