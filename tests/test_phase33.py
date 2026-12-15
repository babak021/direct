"""Speech-synced subtitles (5.10.0): alignment of the typed script to what Hermes heard, blocks, markup, queue round trip."""
import io
import json
import struct
import tempfile
from unittest import mock
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from core import studio_ai, subsync


def heard_of(text, step=0.4):
    return [{"w": w, "s": round(i * step, 2), "e": round(i * step + step - 0.05, 2)} for i, w in enumerate(text.split())]


def wav(seconds=1.0, sr=16000):
    n = int(seconds * sr)
    return b"RIFF" + struct.pack("<I", 36 + n * 2) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, sr, sr * 2, 2, 16) + b"data" + struct.pack("<I", n * 2) + b"\0\0" * n


class Align(SimpleTestCase):
    def words(self, subs):
        return [(w, t) for x in subs for w, t in zip(subsync._clean(x["t"]).replace("*", "").replace("[", "").replace("]", "").split(), x["w"])]

    def test_typed_spelling_with_heard_times(self):
        out = subsync.build(heard_of("سلام من یکی از اعزای کادر درمانم"), "سلام! من یکی از اعضای کادر درمانم.", 4)
        ws = self.words(out)
        self.assertEqual([w for w, _ in ws][:5], ["سلام!", "من", "یکی", "از", "اعضای"])     # misheard "اعزای" -> typed "اعضای"
        self.assertEqual(ws[4][1], [1.6, 1.95])                                              # ...at the heard time

    def test_half_space_split_and_extra_heard_word(self):
        heard = heard_of("راویس ویزا کمکم میکنه اممم که مهاجرت کنم")
        out = subsync.build(heard, "راویس ویزا کمکم می کنه که مهاجرت کنم", 4)
        ws = self.words(out)
        self.assertEqual([w for w, _ in ws], ["راویس", "ویزا", "کمکم", "می", "کنه", "که", "مهاجرت", "کنم"])
        s, e = heard[3]["s"], heard[3]["e"]
        self.assertTrue(s <= ws[3][1][0] < ws[4][1][0] < e)                                  # "میکنه" shared by "می" + "کنه"
        self.assertEqual(ws[5][1], [heard[5]["s"], heard[5]["e"]])                           # "اممم" skipped, "که" keeps its time

    def test_unheard_words_are_interpolated_in_order(self):
        out = subsync.build(heard_of("من پرستار هستم"), "من یک پرستار خوب هستم", 3)
        t = [x for s in out for x in s["w"]]
        self.assertEqual(len(t), 5)
        self.assertTrue(all(t[i][0] <= t[i + 1][0] for i in range(4)), t)

    def test_no_script_uses_heard_words_and_blocks_break_on_pauses(self):
        heard = heard_of("این ویدیو مخصوص توست") + [{"w": "اگر", "s": 3.0, "e": 3.3}, {"w": "پرستار", "s": 3.3, "e": 3.8}, {"w": "هستی", "s": 3.8, "e": 4.1}]
        out = subsync.build(heard, "", 5)
        self.assertEqual(len(out), 2)
        self.assertLessEqual(out[0]["e"], out[1]["s"])
        self.assertTrue(all(len(x["w"]) == len(subsync._clean(x["t"]).split()) for x in out))

    def test_hermes_emphasis_becomes_markup_else_one_auto_keyword(self):
        heard = heard_of("ما در راویس ویزا یک برنامه ویژه داریم")
        heard[2]["k"], heard[3]["k"], heard[6]["k"] = "box", "box", "key"
        out = subsync.build(heard, "", 4)
        joined = " ".join(x["t"] for x in out)
        self.assertIn("[راویس ویزا]", joined)
        self.assertIn("*ویژه*", joined)
        auto = subsync.build(heard_of("این برنامه مخصوص پرستارها است"), "", 3)
        self.assertEqual(sum(x["t"].count("*") for x in auto), 2)                              # exactly one keyword

    def test_bad_input(self):
        for bad in ([], [{"w": "x"}], "nope", [{"w": "", "s": 0, "e": 1}]):
            with self.assertRaises(ValueError):
                subsync.build(bad)
        out = subsync.build([{"w": "a*[b]|", "s": 0, "e": 0.5}, {"w": "ok", "s": "x", "e": 1}], "")
        self.assertEqual(out[0]["t"], "ab")                                                   # markup chars from the model are stripped


def cmd(*a, stdin=b""):
    out = io.StringIO()
    with mock.patch("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin))):
        call_command("studio", *a, stdout=out)
    return out.getvalue().strip()


class Queue(TestCase):
    def setUp(self):
        cache.clear()
        o = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        o.enable()
        self.addCleanup(o.disable)
        self.client.force_login(User.objects.create_user("u", password="U-pass-12345!"))

    def send(self, audio=None, script="سلام من پرستارم", duration="2"):
        r = self.client.post("/studio/ai/job/", {"kind": "subs", "prompt": script, "duration": duration,
                                                 "audio": SimpleUploadedFile("v.wav", audio if audio is not None else wav(), content_type="audio/wav")})
        return r.status_code, r.json()

    def test_button_follows_hermes_caps(self):
        self.assertNotIn('id="subAuto"', self.client.get("/studio/").content.decode())
        self.assertEqual(self.send()[0], 503)
        cmd("caps", "--subs", "on")
        self.assertIn('id="subAuto"', self.client.get("/studio/").content.decode())

    def test_round_trip(self):
        cmd("caps", "--subs", "on")
        code, j = self.send()
        self.assertEqual(code, 200)
        with self.assertRaises(CommandError):
            cmd("audio", j["id"])                                   # not taken yet
        req = json.loads(cmd("next"))
        self.assertEqual((req["kind"], req["prompt"], req["duration"]), ("subs", "سلام من پرستارم", 2.0))
        self.assertIn(f"direct-panel studio audio {j['id']}", req["audio"])
        with mock.patch("sys.stdout") as so:
            call_command("studio", "audio", j["id"])
        self.assertTrue(so.buffer.write.call_args[0][0].startswith(b"RIFF"))
        with self.assertRaises(CommandError):
            cmd("done", j["id"], stdin=b"not json")
        words = {"words": heard_of("سلام من پرستارم", 0.5)}
        self.assertEqual(cmd("done", j["id"], stdin=json.dumps(words).encode()), "saved json")
        st = self.client.get(f"/studio/ai/job/{j['id']}/").json()
        self.assertEqual((st["state"], st["mime"]), ("done", "application/json"))
        subs = json.loads(b"".join(self.client.get(st["src"]).streaming_content))["subs"]
        self.assertEqual(subs[0]["w"][2], [1.0, 1.45])
        self.assertFalse(any(p.endswith(".wav") for p in __import__("os").listdir(studio_ai._dir())))   # voice removed when done

    def test_limits(self):
        cmd("caps", "--subs", "on")
        self.assertEqual(self.send(audio=b"<html>")[0], 400)
        self.assertEqual(self.send(duration="0")[0], 400)
        with mock.patch.object(studio_ai, "WAV_MAX", 100):
            self.assertEqual(self.send()[0], 400)
