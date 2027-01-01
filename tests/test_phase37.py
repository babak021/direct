"""WhatsApp/Telegram: a keyword always brings its template; no limits, long texts are split and arrive complete."""
from unittest import mock
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from automation import humanize
from automation.handlers import pace, think
from automation.models import Contact, Inbound, Outbound, Rule
from channels_.models import Account


class Split(SimpleTestCase):
    def test_nothing_is_lost_and_every_part_fits(self):
        for text in ("سلام دنیا. " * 2000, "خط\n\n" * 3000, "x" * 9000, "😀" * 5000, "a" + "😀" * 5000):
            parts = humanize.split(text, 4096)
            self.assertTrue(all(0 < len(p.encode("utf-16-le")) <= 8192 for p in parts))
            self.assertEqual("".join("".join(parts).split()), "".join(text.split()))
        self.assertEqual(humanize.split("x" * 4096, 4096), ["x" * 4096])


class Keyword(TestCase):
    def setUp(self):
        cache.clear()
        self.n = 0
        self.wa = Account.objects.create(kind="wa", external_id="w")
        Rule.objects.create(account=self.wa, name="start", trigger="welcome", messages=["خوش آمدید"])
        Rule.objects.create(account=self.wa, name="list", trigger="dm", keywords=["لیست"], messages=["متن لیست"])
        self.c = Contact.objects.create(account=self.wa, external_id="1@s", last_inbound=timezone.now())

    def say(self, *texts):
        before = list(self.c.outbound.values_list("pk", flat=True))
        for t in texts:
            self.n += 1
            Inbound.objects.create(contact=self.c, text=t, external_id=f"m{self.n}")
        think({"contact": self.c.pk})
        self.c.refresh_from_db()
        return list(self.c.outbound.exclude(pk__in=before).values_list("text", flat=True))

    def test_keyword_after_welcome_after_handoff_and_again(self):
        self.assertEqual(self.say("سلام"), ["خوش آمدید"])
        self.assertEqual(self.say("لیست"), ["متن لیست"])          # was handed to a human
        self.assertEqual(self.say("یک سؤال دارم"), [])
        self.assertTrue(self.c.human)
        self.assertEqual(self.say("لیست را دیدم ممنون"), [])      # conversation with the operator
        self.assertEqual(self.say("سلام", "لیست"), ["متن لیست"])
        self.assertTrue(self.c.human)

    def test_first_message_is_the_keyword(self):
        self.assertEqual(self.say("لیست"), ["متن لیست"])

    def test_keyword_inside_a_sentence_never_counts(self):
        self.assertEqual(self.say("سلام لیست را بفرستید"), ["خوش آمدید"])
        self.assertEqual(self.say("لیست را می‌خواهم"), [])
        self.assertTrue(self.c.human)
        self.assertEqual(self.say("لیست."), ["متن لیست"])

    def test_opted_out_stays_silent(self):
        Contact.objects.filter(pk=self.c.pk).update(opted_out=True)
        self.assertEqual(self.say("لیست"), [])


class ButtonsOfAKeywordTemplate(TestCase):
    def test_tap_still_answers(self):
        cache.clear()
        tg = Account.objects.create(kind="tg", external_id="2")
        Rule.objects.create(account=tg, name="m", trigger="dm", keywords=["منو"], messages=["انتخاب"], buttons=[{"title": "آدرس", "payload": "آدرس"}],
                            flow={"آدرس": {"text": "تهران", "buttons": []}})
        c = Contact.objects.create(account=tg, external_id="7", last_inbound=timezone.now())
        for i, t in enumerate(("منو", "آدرس")):
            Inbound.objects.create(contact=c, text=t, external_id=f"b{i}")
            think({"contact": c.pk})
        self.assertEqual(set(c.outbound.values_list("text", flat=True)), {"انتخاب", "تهران"})


class NoLimits(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("a", "", "p")
        self.client.login(username="a", password="p")
        self.tg = Account.objects.create(kind="tg", external_id="1", username="bot")
        self.tg.set_token("t")
        self.tg.save()
        self.c = Contact.objects.create(account=self.tg, external_id="9", last_inbound=timezone.now())

    def test_long_template_is_saved_and_sent_complete_with_buttons_last(self):
        long = "یک خط از متن. " * 700
        self.client.post("/telegram/templates/new/", {"name": "t", "trigger": "dm", "keywords_t": "متن", "active": "on",
                         "messages_t": "\n---\n".join([long] + ["کوتاه"] * 7), "buttons_j": '[{"title":"ب","reply":"%s"}]' % ("ج" * 5000)})
        r = Rule.objects.get()
        self.assertEqual(len(r.flow["ب"]["text"]), 5000)
        Inbound.objects.create(contact=self.c, text="متن", external_id="a")
        think({"contact": self.c.pk})
        Outbound.objects.update(due_at=timezone.now())
        with mock.patch("channels_.telegram.api") as api:
            pace({})
        sent = [x.kwargs for x in api.call_args_list if x.args[1] == "sendMessage"]
        self.assertEqual(len(sent), 10)
        self.assertTrue(all(len(x["text"]) <= 4096 for x in sent))
        self.assertEqual("".join("".join(x["text"] for x in sent[:3]).split()), "".join(long.split()))
        self.assertEqual([i for i, x in enumerate(sent) if "reply_markup" in x], [9])

    def test_long_manual_reply(self):
        self.client.post(f"/telegram/chat/{self.c.pk}/", {"act": "reply", "text": "الف " * 2000})
        rows = list(self.c.outbound.order_by("seq").values_list("text", flat=True))
        self.assertEqual((len(rows), sum(t.count("الف") for t in rows)), (2, 2000))
        self.assertNotIn('maxlength="1000"', self.client.get(f"/telegram/chat/{self.c.pk}/").content.decode())

    def test_no_daily_limit(self):
        now = timezone.now()
        Outbound.objects.bulk_create([Outbound(contact=self.c, text="x", status="sent", sent_at=now, due_at=now) for _ in range(600)])
        o = Outbound.objects.create(contact=self.c, text="y", due_at=now)
        with mock.patch("channels_.telegram.send"):
            pace({})
        o.refresh_from_db()
        self.assertEqual(o.status, "sent")

    def test_backup_of_a_long_template_can_be_imported(self):
        from core import portable
        Rule.objects.create(account=self.tg, name="t", trigger="welcome", messages=["م" * 20000], buttons=[{"title": str(i), "payload": str(i)} for i in range(9)])
        data = portable.export(list(Rule.objects.all()))
        Rule.objects.all().delete()
        self.assertEqual(portable.import_rules(data, active=True)["skipped"], [])
        self.assertEqual(len(Rule.objects.get().messages[0]), 20000)
