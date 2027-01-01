"""Entering a section clears its number; the unread dot of each chat stays."""
from datetime import timedelta
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from automation.models import Contact, Inbound
from channels_.models import Account
from inbox.models import WaMsg


class SectionBadges(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("a", "", "p")
        self.client.login(username="a", password="p")
        self.c = {k: Contact.objects.create(account=Account.objects.create(kind=k, external_id=k, username=k), external_id=k + "1", last_inbound=timezone.now()) for k in ("ig", "wa", "tg")}

    def n(self):
        cache.clear()
        return self.client.get("/inbox/unread/").json()

    def msg(self, k, i, **kw):
        WaMsg.objects.create(contact=self.c[k], wa_id=f"{k}{i}", text="x", at=kw.pop("at", timezone.now()), **kw)

    def test_number_goes_to_zero_and_only_new_messages_count(self):
        self.msg("wa", 1)
        self.msg("ig", 1)
        Inbound.objects.create(contact=self.c["ig"], kind="comment", text="c", external_id="c1")
        Inbound.objects.create(contact=self.c["tg"], kind="dm", text="t", external_id="t1")
        self.assertEqual(self.n()["p"], {"ig": 2, "wa": 1, "tg": 1})
        h = self.client.get("/whatsapp/").content.decode()
        self.assertEqual(self.n()["p"], {"ig": 2, "wa": 0, "tg": 1})
        self.assertIn("ix-item unread", h)   # the chat itself is still marked
        self.assertIn('data-unread="wa" hidden', h)
        self.client.get("/inbox/ig/dm/")
        got = self.n()
        self.assertEqual((got["p"]["ig"], got["g"]["ig_dm"], got["g"]["ig_comment"]), (0, 0, 1))   # the comment tab still says where the news is
        self.client.get("/telegram/")
        self.assertEqual(self.n()["p"], {"ig": 0, "wa": 0, "tg": 0})
        self.msg("wa", 2, at=timezone.now() - timedelta(minutes=2))   # arrived late, sent before the visit
        self.msg("wa", 3, mine=True)
        self.assertEqual(self.n()["p"], {"ig": 0, "wa": 1, "tg": 0})
        self.client.get("/whatsapp/chat/list/")
        self.assertEqual(self.n()["p"]["wa"], 0)
        self.assertIn("ix-item unread", self.client.get("/whatsapp/?unread=1").content.decode())
        self.client.get(f"/whatsapp/chat/{self.c['wa'].pk}/")
        self.assertNotIn("ix-item unread", self.client.get("/whatsapp/").content.decode())
