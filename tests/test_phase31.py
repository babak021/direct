"""Studio v2 (editor layers/cover/clip tools, image maker): page wiring that unit tests can see; the browser engine is tested in headless Chrome."""
from django.contrib.auth.models import User
from django.test import TestCase


class StudioPages(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("s", password="S-pass-12345!"))

    def test_video_editor_has_the_new_tools(self):
        h = self.client.get("/studio/").content.decode()
        for k in ('id="addText"', 'id="addEmoji"', 'id="logo"', 'name="fit"', 'id="safe"', 'id="speed"', 'id="split"', 'id="silence"',
                  'id="duck"', 'id="loud"', 'id="coverGo"', 'id="pimg"', "image/jpeg"):
            self.assertIn(k, h, k)

    def test_image_maker_works_without_an_ai_model(self):
        h = self.client.get("/studio/images/").content.decode()
        for k in ('id="canvas"', 'id="tpls"', 'id="addTitle"', 'id="exUse"', "studio/images.js", "kind=post&amp;from=studio"):
            self.assertIn(k, h, k)
        self.assertIn("فعال نمی‌باشد", h)          # the AI part alone stays disabled

    def test_studio_handoff_script_runs_in_the_page_body_not_the_title(self):
        h = self.client.get("/posts/new/?kind=post&from=studio").content.decode()
        title = h.split("<title>")[1].split("</title>")[0]
        self.assertNotIn("<script", title)
        self.assertIn("StudioHandoff.take()", h.split("<body")[1])
        self.assertIn("takeCover", h)
        self.assertNotIn("StudioHandoff", self.client.get("/posts/new/?kind=post").content.decode())
