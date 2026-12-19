import io
import os

os.environ["GTM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from app import llm  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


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


def _analyze(name, data, mime):
    r = client.post("/api/analyze", data={"company_name": "FleetPilot"}, files={"deck": (name, data, mime)})
    assert r.status_code == 200, r.text
    return r.json()


def test_pdf_deck_text_and_images_reach_llm():
    j = _analyze("deck.pdf", make_pdf(), "application/pdf")
    assert j["deck_slides"] == 2 and j["deck_text_chars"] > 30
    sent = llm.last_prompts["S2_classify"]
    assert "automates dispatch planning" in sent["prompt"]
    assert "deck:slide-1" in sent["prompt"]
    assert sent["images"] == ["deck:slide-2"]
    assert any("sent to Gemini as images" in w for w in j["warnings"])


def test_pptx_deck_text_and_images_reach_llm():
    j = _analyze("deck.pptx", make_pptx(),
                 "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    assert j["deck_slides"] == 2
    sent = llm.last_prompts["S2_classify"]
    assert "Per-seat SaaS for dispatchers" in sent["prompt"]
    assert sent["images"] == ["deck:slide-2"]


def test_rejects_other_file_types():
    r = client.post("/api/analyze", data={"company_name": "X"}, files={"deck": ("deck.key", b"abc", "application/octet-stream")})
    assert r.status_code == 400


def test_final_pdf_contains_everything(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.VAR", tmp_path)
    monkeypatch.setattr("app.main.AUDIT", tmp_path / "audit.jsonl")
    j = _analyze("deck.pdf", make_pdf(), "application/pdf")
    sid = j["session_id"]
    assert client.get(f"/api/final/{sid}.pdf").status_code == 400  # needs strategy first
    client.post("/api/strategy", json={"session_id": sid, "answers": {"Q2": "Head of Operations"}})
    client.post("/api/competitors", json={"session_id": sid})
    client.post("/api/leads", data={"session_id": sid, "use_sample": "true", "sender_name": "Jo Founder",
                                    "sender_email": "jo@fleetpilot.test", "postal_address": "1 Main St, Austin TX"})
    r = client.get(f"/api/final/{sid}.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    text = " ".join(text.split())
    for needle in ["GTM report: FleetPilot", "1. Inputs", "deck.pdf", "2. Analysis", "business_model",
                   "3. Follow-up questions", "Head of Operations", "4. GTM strategy", "Ideal customer profiles",
                   "Personas", "7-day plan", "5. Competitor intelligence", "6. Leads and scores", "sample_demo",
                   "7. Outreach drafts", "unsubscribe", "1 Main St, Austin TX", "MOCK MODE"]:
        assert needle in text, needle
