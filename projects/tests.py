"""End-to-end tests of the seven-step flow through the Django API the dashboard calls."""
import io
import json
import os
from unittest import mock

os.environ["GTM_MOCK"] = "1"

from django.core.cache import cache  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import TestCase, override_settings  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from accounts.models import User  # noqa: E402
from app import llm, pipeline  # noqa: E402


def _png():
    img = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(img).text((20, 140), "ARR $40k, 12 pilots", fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def make_pdf():
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, "FleetPilot automates dispatch planning for mid-size trucking fleets.")
    c.showPage()
    c.drawImage(ImageReader(io.BytesIO(_png())), 72, 400, 400, 300)  # image-only slide
    c.showPage()
    c.save()
    return buf.getvalue()


def make_pptx():
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "FleetPilot"
    s1.placeholders[1].text = "Per-seat SaaS for dispatchers at trucking fleets with 50-500 trucks."
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    s2.shapes.add_picture(io.BytesIO(_png()), Inches(1), Inches(1))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


@override_settings(SECURE_SSL_REDIRECT=False)
class FlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="founder@example.org", password="long secret phrase 849!")
        self.client.force_login(self.user)

    def classify_call(self, deck):
        """Run analysis and return what the classify step sent to the model."""
        with mock.patch.object(pipeline, "generate_json", wraps=llm.generate_json) as spy:
            r = self.analyze(deck=deck)
        self.assertEqual(r.status_code, 200, r.content)
        call = next(c for c in spy.call_args_list if c.args[0] == "S2_classify")
        images = [im["label"] for im in call.kwargs.get("images") or []]
        return r.json(), call.args[1], images

    def analyze(self, **data):
        return self.client.post("/api/projects/analyze/", data={"company_name": "FleetPilot", **data})

    def act(self, project, action, body):
        r = self.client.post(f"/api/projects/{project['id']}/{action}/",
                             data=json.dumps({"revision": project["revision"], **body}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_requires_some_input(self):
        self.assertEqual(self.analyze().status_code, 400)

    def test_rejects_other_file_types(self):
        r = self.analyze(deck=SimpleUploadedFile("deck.key", b"abc"))
        self.assertEqual(r.status_code, 400)

    def test_pdf_deck_text_and_images_reach_llm(self):
        p, prompt, images = self.classify_call(SimpleUploadedFile("deck.pdf", make_pdf(), "application/pdf"))
        self.assertIn("automates dispatch planning", prompt)
        self.assertIn("deck:slide-1", prompt)
        self.assertEqual(images, ["deck:slide-2"])
        self.assertTrue(any("sent to Gemini as images" in w for w in p["state"]["warnings"]))

    def test_pptx_deck_text_and_images_reach_llm(self):
        mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        _, prompt, images = self.classify_call(SimpleUploadedFile("deck.pptx", make_pptx(), mime))
        self.assertIn("Per-seat SaaS for dispatchers", prompt)
        self.assertEqual(images, ["deck:slide-2"])

    def test_full_flow_to_final_pdf(self):
        r = self.analyze(pitch_text="We automate dispatch for trucking fleets.",
                         deck=SimpleUploadedFile("deck.pdf", make_pdf(), "application/pdf"))
        self.assertEqual(r.status_code, 200, r.content)
        p = r.json()
        self.assertTrue(p["state"]["questions"])
        q = p["state"]["questions"][0]["id"]
        pid = p["id"]
        self.assertEqual(self.client.get(f"/api/projects/{pid}/download/report.pdf/").status_code, 400)

        p = self.act(p, "inputs", {"answers": {q: "Head of Operations"}, "edits": {"vertical": "trucking"}})
        p = self.act(p, "strategy", {"answers": {q: "Head of Operations"}, "edits": {"vertical": "trucking"}})
        self.assertIn("icps", p["state"]["strategy"])
        p = self.act(p, "competitors", {})
        self.assertTrue(p["state"]["competitors"])

        r = self.client.post(f"/api/projects/{pid}/leads/", data={
            "revision": p["revision"], "use_sample": "true", "sender_name": "Jo Founder",
            "sender_email": "jo@fleetpilot.test", "sender_postal_address": "1 Main St, Austin TX"})
        self.assertEqual(r.status_code, 200, r.content)
        p = r.json()
        drafts = p["state"]["drafts"]
        self.assertTrue(drafts)
        blocked = next(i for i, d in enumerate(drafts) if not d["sendable"])
        ok = next(i for i, d in enumerate(drafts) if d["sendable"])
        emails = lambda i: [{"subject": e["subject"], "body": "Hi"} for e in drafts[i]["emails"]]  # noqa: E731
        r = self.client.post(f"/api/projects/{pid}/review/", content_type="application/json", data=json.dumps(
            {"revision": p["revision"], "index": blocked, "approved": True, "emails": emails(blocked)}))
        self.assertEqual(r.status_code, 400)
        p = self.act(p, "review", {"index": ok, "approved": True, "emails": emails(ok)})
        self.assertEqual(p["state"]["drafts"][ok]["status"], "approved")

        exp = self.client.get(f"/api/projects/{pid}/download/approved.json/").json()
        self.assertEqual(len(exp["approved_sequences"]), 1)
        md = self.client.get(f"/api/projects/{pid}/download/strategy.md/").content.decode()
        self.assertIn("# GTM strategy: FleetPilot", md)

        r = self.client.get(f"/api/projects/{pid}/download/report.pdf/")
        self.assertEqual(r["Content-Type"], "application/pdf")
        text = " ".join(" ".join(pg.extract_text() for pg in PdfReader(io.BytesIO(r.content)).pages).split())
        for needle in ["GTM report: FleetPilot", "deck.pdf", "business_model", "Head of Operations",
                       "Ideal customer profiles", "7-day plan", "Competitor intelligence", "unsubscribe",
                       "1 Main St, Austin TX"]:
            self.assertIn(needle, text, needle)

    def test_other_accounts_cannot_open_project(self):
        p = self.analyze(pitch_text="We automate dispatch.").json()
        other = User.objects.create_user(email="other@example.org", password="another long phrase 123!")
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/api/projects/{p['id']}/").status_code, 404)
