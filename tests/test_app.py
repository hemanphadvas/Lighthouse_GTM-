import io
import os
from datetime import date

os.environ["GTM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import leads as L  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _pdf_bytes():
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_full_flow_mock(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.VAR", tmp_path)
    monkeypatch.setattr("app.main.AUDIT", tmp_path / "audit.jsonl")
    r = client.post("/api/analyze", data={"company_name": "Acme", "pitch_text": "We automate dispatch for trucking fleets."},
                    files={"deck": ("deck.pdf", _pdf_bytes(), "application/pdf")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["profile"]["company_name"]["value"] == "Acme"
    assert j["profile"]["company_name"]["source"] == "founder"
    assert 5 <= len(j["questions"]) <= 10
    assert any("sent to Gemini as images" in w for w in j["warnings"])  # blank page rendered and sent as image
    sid = j["session_id"]

    r = client.post("/api/strategy", json={"session_id": sid, "answers": {"Q1": "10k-50k"}, "profile_edits": {"vertical": "trucking"}})
    assert r.status_code == 200, r.text
    p = r.json()["context_packet"]["profile"]
    assert p["acv_band"] == {"value": "10k-50k", "confidence": 1.0, "evidence": "answer:Q1", "source": "founder"}
    assert p["vertical"]["source"] == "founder"

    r = client.post("/api/leads", data={"session_id": sid, "use_sample": "true", "sender_name": "Jo", "sender_email": "jo@acme.test",
                                        "postal_address": "1 Main St", "do_not_contact": "ledgerly.example"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert all(l["origin"] == "sample_demo" for l in j["leads"])
    assert not any(l["company"]["domain"] == "ledgerly.example" for l in j["leads"])
    assert j["dropped"][0]["reason"] == "on do-not-contact list"
    body = j["drafts"][0]["emails"][0]["body"]
    assert "unsubscribe" in body and "drafted with AI" in body and "1 Main St" in body
    # no-email lead can't be approved
    blocked = next(i for i, l in enumerate(j["leads"]) if not l["score"]["sendable"])
    assert client.post("/api/approve", json={"session_id": sid, "lead_index": blocked, "approved": True}).status_code == 400
    ok = next(i for i, l in enumerate(j["leads"]) if l["score"]["sendable"])
    assert client.post("/api/approve", json={"session_id": sid, "lead_index": ok, "approved": True}).json()["status"] == "approved"
    exp = client.get(f"/api/export/{sid}").json()
    assert len(exp["approved_sequences"]) == 1
    assert (tmp_path / "audit.jsonl").read_text().count("approve") >= 1

    r = client.post("/api/competitors", json={"session_id": sid})
    c = r.json()["competitors"][0]
    assert c["signals_dropped"] == 1 and len(c["signals"]) == 1
    assert client.get(f"/api/report/{sid}.md").text.startswith("# GTM strategy: Acme")


def test_score_caps():
    lead = {"contact": {"email": None, "email_status": "not_found"}, "signals": [{"date": "2020-01-01"}]}
    full = {k: {"score": 1, "evidence": "x"} for k in L.WEIGHTS}
    s = L.compute_score(lead, full, today=date(2026, 12, 19))
    assert s["parts"]["timing"]["points"] == 7.5  # 30% of 25
    assert s["total"] == 82
    assert s["sendable"] is False


def test_csv_import_never_llm_email():
    rows = L.parse_csv("Company,Domain,Name,Title,Email\nX,x.io,Al,CEO,al@x.io\n", "csv")
    assert rows[0]["contact"]["email_source"] == "csv_import"
    assert rows[0]["contact"]["email_status"] == "unknown"  # unverified until a verifier says otherwise


def test_requires_some_input():
    r = client.post("/api/analyze", data={"company_name": "Empty"})
    assert r.status_code == 400
