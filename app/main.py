"""Lighthouse GTM MVP: FastAPI app serving one plain page and the pipeline API."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel

from . import intake as I
from . import leads as L
from . import pipeline as P
from .report import build_final_pdf
from .llm import LLMError, is_mock, ledger, model_name

ROOT = Path(__file__).resolve().parent
VAR = Path(os.environ.get("GTM_DATA_DIR", ROOT.parent / "var"))
AUDIT = VAR / "audit.jsonl"

app = FastAPI(title="Lighthouse GTM MVP")
SESSIONS: dict[str, dict[str, Any]] = {}
_audit_lock = threading.Lock()


def audit(event: str, **kw) -> None:
    """FR-J5: append-only audit log of approvals and exports."""
    VAR.mkdir(parents=True, exist_ok=True)
    with _audit_lock, AUDIT.open("a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **kw}) + "\n")


def _session(sid: str) -> dict:
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "Unknown session. Start again from step 1.")
    return s


@app.exception_handler(LLMError)
async def _llm_error(_, exc: LLMError):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config():
    return {"mock": is_mock(), "model": model_name(), "key_present": bool(os.environ.get("GEMINI_API_KEY")),
            "sending_enabled": False}


@app.post("/api/analyze")
async def analyze(
    company_name: str = Form(...),
    website_url: str = Form(""),
    pitch_text: str = Form(""),
    goal: str = Form(""),
    target_preferences: str = Form(""),
    competitors: str = Form(""),
    deck: UploadFile | None = File(None),
):
    """S1 intake + S2 classify + S3 questions."""
    warnings: list[str] = []
    site = {"domain": "", "pages": [], "skipped": []}
    if website_url.strip():
        try:
            site = I.crawl_site(website_url)
        except Exception as e:  # network errors shouldn't block a pitch-only analysis
            warnings.append(f"Website could not be read: {type(e).__name__}")
        if not site["pages"]:
            warnings.append("No website pages could be read; analysis relies on the pitch only.")
    deck_data = None
    if deck is not None and deck.filename:
        raw = await deck.read()
        try:
            deck_data = I.extract_deck(deck.filename, raw)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            raise HTTPException(400, f"Could not read the deck: {type(e).__name__}")
        sent = [im["label"] for im in deck_data["images"]]
        missed = [n for n in deck_data["image_only_slides"] if f"deck:slide-{n}" not in sent]
        if sent:
            warnings.append(f"{len(sent)} image-only slide(s) sent to Gemini as images: {', '.join(sent)}.")
        if missed:
            warnings.append(f"Slides {missed} have no text and no readable image; they were not analysed.")
    if not site["pages"] and not pitch_text.strip() and not (deck_data and any(s["text"] for s in deck_data["slides"])):
        raise HTTPException(400, "Give at least a readable website, a pitch, or a deck with text.")
    intake = {"company_name": company_name.strip(), "website_url": website_url.strip(), "pitch_text": pitch_text,
              "goal": goal, "target_preferences": target_preferences, "competitors": competitors,
              "site": site, "deck": deck_data}
    profile = P.classify(intake)
    qs = P.questions(profile)
    sid = uuid.uuid4().hex
    SESSIONS[sid] = {"intake": intake, "profile": profile, "questions": qs}
    return {"session_id": sid, "profile": profile, "questions": qs, "warnings": warnings,
            "pages_read": [{"url": p["url"], "title": p["title"]} for p in site["pages"]],
            "pages_skipped": site["skipped"],
            "deck_slides": len(deck_data["slides"]) if deck_data else 0,
            "deck_text_chars": sum(len(s["text"]) for s in deck_data["slides"]) if deck_data else 0}


class StrategyIn(BaseModel):
    session_id: str
    profile_edits: dict[str, str] = {}
    answers: dict[str, Any] = {}


@app.post("/api/strategy")
def make_strategy(body: StrategyIn):
    """FR-B2/B4 merge edits + answers into the Context Packet, then S4 strategy."""
    s = _session(body.session_id)
    profile = json.loads(json.dumps(s["profile"]))
    for field, val in body.profile_edits.items():
        if field in profile and isinstance(profile[field], dict) and val.strip() and val.strip() != profile[field]["value"]:
            profile[field] = {"value": val.strip(), "confidence": 1.0, "evidence": "founder edit", "source": "founder"}
    packet = P.build_context_packet(s["intake"], profile, s["questions"], body.answers)
    strat = P.strategy(packet)
    s.update(packet=packet, strategy=strat)
    return {"context_packet": packet, "strategy": strat}


@app.post("/api/leads")
async def leads(
    session_id: str = Form(...),
    use_sample: bool = Form(False),
    sender_name: str = Form(...),
    sender_email: str = Form(...),
    sender_title: str = Form(""),
    sender_company: str = Form(""),
    postal_address: str = Form(...),
    do_not_contact: str = Form(""),
    leads_csv: UploadFile | None = File(None),
):
    """S5 (CSV/sample only) + S6 scoring + S7 drafts. Nothing is sent."""
    s = _session(session_id)
    if "strategy" not in s:
        raise HTTPException(400, "Generate the strategy first.")
    raw: list[dict] = []
    if leads_csv is not None and leads_csv.filename:
        raw += L.parse_csv((await leads_csv.read()).decode("utf-8-sig", errors="replace"), "csv")
    if use_sample:
        raw += L.load_sample()
    if not raw:
        raise HTTPException(400, "Upload a leads CSV or tick 'use sample leads'.")
    kept, dropped = L.dedupe_and_suppress(raw, L.parse_suppression(do_not_contact))
    scored = P.score_leads(s["packet"], s["strategy"], kept)
    sender = {"name": sender_name, "email": sender_email, "title": sender_title,
              "company": sender_company or s["intake"]["company_name"], "postal_address": postal_address}
    drafts = P.draft_sequences(s["packet"], s["strategy"], scored, sender)
    s.update(leads=scored, drafts=drafts, sender=sender)
    return {"leads": scored, "drafts": drafts, "dropped": dropped}


class ApproveIn(BaseModel):
    session_id: str
    lead_index: int
    approved: bool
    emails: list[dict] = []


@app.post("/api/approve")
def approve(body: ApproveIn):
    """FR-F2 approve-first: founder approves each sequence. Approval never sends."""
    s = _session(body.session_id)
    drafts = s.get("drafts") or []
    if not 0 <= body.lead_index < len(drafts):
        raise HTTPException(404, "No such draft.")
    d = drafts[body.lead_index]
    if body.approved and not d["sendable"]:
        raise HTTPException(400, "This lead has no verified email, so it can't be approved for sending.")
    if body.emails:
        for e, new in zip(d["emails"], body.emails):
            e["subject"] = str(new.get("subject", e["subject"]))
            e["body"] = str(new.get("body", e["body"]))
    d["status"] = "approved" if body.approved else "pending_approval"
    audit("approve" if body.approved else "unapprove", session=body.session_id, lead_index=body.lead_index, to=d["to"])
    return {"status": d["status"]}


@app.get("/api/export/{session_id}")
def export(session_id: str):
    s = _session(session_id)
    approved = [d for d in s.get("drafts", []) if d["status"] == "approved"]
    audit("export", session=session_id, count=len(approved))
    return JSONResponse({"sender": s.get("sender"), "approved_sequences": approved,
                         "note": "Sending is not built in this MVP. Send these from your own mailbox."},
                        headers={"Content-Disposition": "attachment; filename=approved_sequences.json"})


@app.get("/api/report/{session_id}.md")
def report_md(session_id: str):
    s = _session(session_id)
    if "strategy" not in s:
        raise HTTPException(400, "No strategy yet.")
    return PlainTextResponse(strategy_markdown(s["intake"]["company_name"], s["strategy"]),
                             headers={"Content-Disposition": "attachment; filename=gtm_strategy.md"})


def strategy_markdown(name: str, st: dict) -> str:
    out = [f"# GTM strategy: {name}", "", st.get("summary", ""), "", "## Ideal customer profiles"]
    for icp in st.get("icps", []):
        out += [f"### {icp.get('rank')}. {icp.get('name')}", icp.get("why", ""),
                f"- Urgency: {icp.get('urgency')}  - Reachability: {icp.get('reachability')}  - Budget: {icp.get('budget')}",
                f"- Triggers: {', '.join(icp.get('triggers', []))}", f"- Sources: {', '.join(icp.get('citations', []))}", ""]
    out.append("## Personas")
    out += [f"- **{p.get('title')}**: {p.get('what_they_care_about','')} Pains: {', '.join(p.get('pains', []))}" for p in st.get("personas", [])]
    out += ["", "## Positioning", st.get("positioning", ""), "", "## Messaging"] + [f"- {m}" for m in st.get("messaging", [])]
    out += ["", "## Channels"] + [f"{c.get('priority')}. {c.get('channel')}: {c.get('why')}" for c in st.get("channels", [])]
    out += ["", "## 7-day plan"] + [f"- Day {d.get('day')}: {d.get('task')}" for d in st.get("seven_day_plan", [])]
    out += ["", "## Assumptions to test"] + [f"- {a}" for a in st.get("assumptions_to_test", [])]
    return "\n".join(out) + "\n"


class CompIn(BaseModel):
    session_id: str


@app.post("/api/competitors")
def competitor_report(body: CompIn):
    s = _session(body.session_id)
    if "packet" not in s:
        raise HTTPException(400, "Generate the strategy first.")
    names = [n.strip() for n in s["intake"].get("competitors", "").split(",") if n.strip()]
    names += [n for n in s["profile"].get("competitors_mentioned", []) if n not in names]
    report = P.competitors(s["packet"], names[:6])
    s["competitors"] = report
    return {"competitors": report}


@app.get("/api/final/{session_id}.pdf")
def final_pdf(session_id: str):
    """Final downloadable PDF with every input, answer, the analysis, strategy, competitors, leads and drafts."""
    s = _session(session_id)
    if "strategy" not in s:
        raise HTTPException(400, "Generate the strategy first.")
    audit("final_pdf", session=session_id)
    name = "".join(c for c in s["intake"]["company_name"] if c.isalnum() or c in "-_") or "startup"
    return Response(build_final_pdf(s, mock=is_mock()), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="gtm_report_{name}.pdf"'})


@app.get("/api/usage")
def usage():
    return ledger.summary()
