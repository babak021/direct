"""P1 data security: encrypted backups, secret redaction, Fernet rotation, retention, private media, WhatsApp history default."""
import importlib.util
import io
import os
import re
from datetime import timedelta

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, rel))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


class BackupCrypto(SimpleTestCase):
    def setUp(self):
        self.m = _load("deploy/bkcrypt.py", "bkcrypt")
        self.priv, self.pub = self.m.keygen()

    def enc(self, data, pub=None):
        out = io.BytesIO(); self.m.enc(pub or self.pub, io.BytesIO(data), out); return out.getvalue()

    def dec(self, blob, priv=None):
        out = io.BytesIO(); self.m.dec(priv or self.priv, io.BytesIO(blob), out); return out.getvalue()

    def test_roundtrip_multi_chunk_and_empty(self):
        for data in (b"", b"x", os.urandom(self.m.CHUNK), os.urandom(self.m.CHUNK * 2 + 17)):
            blob = self.enc(data)
            self.assertTrue(blob.startswith(self.m.MAGIC))
            if len(data) >= 16:                                  # a 1-byte plaintext can appear in random ciphertext by chance
                self.assertNotIn(data[:64], blob)
            self.assertEqual(self.dec(blob), data)

    def test_each_file_has_its_own_key_material(self):
        self.assertNotEqual(self.enc(b"same"), self.enc(b"same"))

    def test_wrong_key_tamper_truncation_reorder_and_extra_data_all_fail(self):
        data = os.urandom(self.m.CHUNK * 2 + 5); blob = self.enc(data)
        bad = bytearray(blob); bad[200] ^= 1
        n0 = len(self.m.MAGIC) + 39
        first = 5 + int.from_bytes(blob[n0 + 1:n0 + 5], "big")
        cases = {"wrong key": (blob, self.m.keygen()[0]), "tampered": (bytes(bad), None), "truncated": (blob[:-100], None),
                 "last chunk dropped": (blob[:n0 + first * 2], None), "extra": (blob + b"x", None),
                 "reordered": (blob[:n0] + blob[n0 + first:n0 + first * 2] + blob[n0:n0 + first] + blob[n0 + first * 2:], None)}
        for why, (b, k) in cases.items():
            with self.assertRaises(SystemExit, msg=why):
                self.dec(b, k)

    def test_keys_are_validated(self):
        with self.assertRaises(SystemExit):
            self.enc(b"x", pub=self.priv)                 # a private key is not accepted as the public key
        with self.assertRaises(SystemExit):
            self.dec(self.enc(b"x"), priv=self.pub)


class Redaction(SimpleTestCase):
    def test_secrets_are_masked_plain_text_is_kept(self):
        from core.redact import redact
        tok = "123456789:AAH" + "x" * 32
        for s in (f"https://api.telegram.org/bot{tok}/sendMessage", f"Authorization: Bearer abc.def-ghi_jkl", "api_key=sk-" + "a" * 30,
                  "token=ghp_" + "a" * 36, "DPK1-" + "b" * 43, "/setup/?t=" + "0" * 32, '{"password": "hunter22x"}'):
            out = redact(s)
            self.assertIn("***", out, s)
            for secret in (tok, "abc.def-ghi_jkl", "a" * 30, "b" * 43, "0" * 32, "hunter22x"):
                self.assertNotIn(secret, out, s)
        self.assertEqual(redact("سلام، پیام ارسال نشد (کد 429)"), "سلام، پیام ارسال نشد (کد 429)")

    def test_failed_job_error_is_redacted(self):
        from jobs import worker
        self.assertIs(worker.redact, __import__("core.redact", fromlist=["x"]).redact)


class FernetRotation(TestCase):
    def test_new_key_first_old_still_reads_rotate_rewrites(self):
        import core.crypto as c
        from cryptography.fernet import MultiFernet
        old, new = Fernet.generate_key(), Fernet.generate_key()
        saved = c._f
        try:
            c._f = MultiFernet([Fernet(old)]); token = c.enc("zernio-key")
            c._f = MultiFernet([Fernet(new), Fernet(old)])
            self.assertEqual(c.dec(token), "zernio-key")
            from core.models import Setting
            Setting.objects.create(key="k", value=token, secret=True)
            from django.core.management import call_command
            call_command("rotate_keys", stdout=io.StringIO())
            c._f = MultiFernet([Fernet(new)])                  # old key removed: everything still decrypts
            self.assertEqual(Setting.get("k"), "zernio-key")
        finally:
            c._f = saved


class Retention(TestCase):
    def setUp(self):
        from channels_.models import Account
        from automation.models import Contact
        self.acc = Account.objects.create(kind="wa", external_id="1@s")
        self.c = Contact.objects.create(account=self.acc, external_id="2@s")

    def test_off_by_default_and_deletes_only_old_finished_rows(self):
        from automation.handlers import retention
        from automation.models import Contact, Inbound, Outbound
        from inbox.models import WaMsg
        now, old = timezone.now(), timezone.now() - timedelta(days=40)
        Inbound.objects.create(contact=self.c, kind="dm", text="old", external_id="i1", processed=True)
        Inbound.objects.create(contact=self.c, kind="dm", text="new", external_id="i2", processed=True)
        Inbound.objects.create(contact=self.c, kind="dm", text="unprocessed", external_id="i3", processed=False)
        Inbound.objects.filter(external_id__in=("i1", "i3")).update(created=old)
        Outbound.objects.create(contact=self.c, text="sent", status="sent", due_at=now)
        Outbound.objects.create(contact=self.c, text="pending", status="pending", due_at=now)
        Outbound.objects.update(created=old)
        WaMsg.objects.create(contact=self.c, wa_id="w1", text="old", at=old)
        WaMsg.objects.create(contact=self.c, wa_id="w2", text="new", at=now)
        os.environ.pop("RETENTION_DAYS", None)
        self.assertEqual(retention(), 0)
        os.environ["RETENTION_DAYS"] = "30"
        try:
            self.assertEqual(retention(), 3)
        finally:
            os.environ.pop("RETENTION_DAYS", None)
        self.assertEqual(sorted(Inbound.objects.values_list("external_id", flat=True)), ["i2", "i3"])
        self.assertEqual(list(Outbound.objects.values_list("status", flat=True)), ["pending"])
        self.assertEqual(list(WaMsg.objects.values_list("wa_id", flat=True)), ["w2"])
        self.assertTrue(Contact.objects.filter(pk=self.c.pk).exists())


class MediaAndWhatsApp(SimpleTestCase):
    def test_caddy_serves_only_public_media_names(self):
        caddy = open(os.path.join(HERE, "Caddyfile")).read()
        rx = re.search(r"path_regexp (\S+)", caddy).group(1).replace("\\\\", "\\")
        h = "0123456789abcdef" * 2
        for ok in (f"/media/{h}.jpg", f"/media/{h}.mp4", f"/media/voice/{h}.m4a"):
            self.assertRegex(ok, rx)
        for bad in (f"/media/voice/{h}.src", f"/media/voice/{h}.ogg", "/media/../etc/passwd", f"/media/x/{h}.jpg", "/media/a.jpg", f"/media/{h}.jpg.src"):
            self.assertNotRegex(bad, rx)
        self.assertIn("respond 404", caddy.split("@pubmedia", 1)[1])

    def test_whatsapp_history_import_is_off_by_default(self):
        js = open(os.path.join(HERE, "wa", "index.js")).read()
        self.assertNotIn("syncFullHistory: true", js); self.assertIn("WA_FULL_HISTORY === '1'", js)
        self.assertIn("WA_FULL_HISTORY:-0", open(os.path.join(HERE, "docker-compose.yml")).read())
