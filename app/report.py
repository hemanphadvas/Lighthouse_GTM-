"""Final report PDF (FR-C2): every input, the analysis, Q&A, strategy, competitors, leads and drafts, in one file."""
from __future__ import annotations

import io
import time
from html import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_ss["Heading1"], fontSize=18, spaceAfter=8)
H2 = ParagraphStyle("h2", parent=_ss["Heading2"], fontSize=13, spaceBefore=10, spaceAfter=4)
H3 = ParagraphStyle("h3", parent=_ss["Heading3"], fontSize=11, spaceBefore=6, spaceAfter=2)
BODY = ParagraphStyle("b", parent=_ss["BodyText"], fontSize=9.5, leading=13)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=8, leading=10.5, textColor=colors.HexColor("#555555"))
CELL = ParagraphStyle("c", parent=BODY, fontSize=8, leading=10)


def _p(text, style=BODY):
    return Paragraph(escape(str(text if text is not None else "")).replace("\n", "<br/>"), style)


def _bullets(items, style=BODY):
    return [_p(f"• {i}", style) for i in items or []]


def _table(rows, widths):
    t = Table([[_p(c, CELL) for c in r] for r in rows], colWidths=widths, repeatRows=1, splitInRow=1)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f2f2f2")),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#888888"))
    canvas.drawString(18 * mm, 10 * mm, "Lighthouse GTM · AI-generated from founder inputs; verify before acting")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_final_pdf(session: dict, mock: bool = False) -> bytes:
    intake = session["intake"]
    packet = session.get("packet") or {}
    strat = session.get("strategy") or {}
    profile = packet.get("profile") or session.get("profile") or {}
    story = []
    W = A4[0] - 36 * mm

    story.append(_p(f"GTM report: {intake.get('company_name', '')}", H1))
    story.append(_p(f"Generated {time.strftime('%d %b %Y %H:%M UTC', time.gmtime())}", SMALL))
    if mock:
        story.append(_p("MOCK MODE: model outputs in this report are canned placeholders, not real analysis.", H3))

    # 1. Inputs
    story.append(_p("1. Inputs", H2))
    deck = intake.get("deck") or {}
    rows = [["Input", "Value"],
            ["Company name", intake.get("company_name")],
            ["Website URL", intake.get("website_url") or "(none)"],
            ["Pitch deck", f"{deck.get('filename')} ({len(deck.get('slides', []))} slides; image-only slides read as images: "
                           f"{', '.join(i['label'] for i in deck.get('images', [])) or 'none'})" if deck else "(none)"],
            ["Goal", intake.get("goal") or "(none)"],
            ["Target preferences", intake.get("target_preferences") or "(none)"],
            ["Known competitors", intake.get("competitors") or "(none)"],
            ["Pitch text", (intake.get("pitch_text") or "(none)")]]
    sender = session.get("sender")
    if sender:
        rows.append(["Sender", f"{sender.get('name')} <{sender.get('email')}>, {sender.get('title', '')}; {sender.get('postal_address')}"])
    story.append(_table(rows, [40 * mm, W - 40 * mm]))
    pages = intake.get("site", {}).get("pages", [])
    story.append(_p("Website pages read", H3))
    story += _bullets([p["url"] for p in pages] or ["(none)"], SMALL)
    skipped = intake.get("site", {}).get("skipped", [])
    if skipped:
        story.append(_p("Pages skipped", H3))
        story += _bullets([f"{s['url']} ({s['reason']})" for s in skipped], SMALL)

    # 2. Analysis
    story.append(_p("2. Analysis (intent classification)", H2))
    story.append(_p("Values marked 'founder' came from your edits or answers and override the model.", SMALL))
    rows = [["Field", "Value", "Confidence", "Source", "Evidence"]]
    for k, v in profile.items():
        if isinstance(v, dict) and "value" in v:
            rows.append([k, v["value"], f"{round(v['confidence'] * 100)}%", v.get("source", ""), v.get("evidence", "")])
    story.append(_table(rows, [30 * mm, 52 * mm, 21 * mm, 18 * mm, W - 121 * mm]))
    if profile.get("competitors_mentioned"):
        story.append(_p("Competitors mentioned in sources: " + ", ".join(profile["competitors_mentioned"]), SMALL))

    # 3. Questions and answers
    story.append(_p("3. Follow-up questions and your answers", H2))
    answers = {a["id"]: a["answer"] for a in packet.get("answers", [])}
    rows = [["#", "Question", "Your answer", "Fills"]]
    for q in session.get("questions", []):
        rows.append([q["id"], q["text"], answers.get(q["id"], "(not answered)"), q.get("fills_field", "")])
    story.append(_table(rows, [10 * mm, 80 * mm, W - 120 * mm, 30 * mm]))

    # 4. Strategy
    if strat:
        story.append(PageBreak())
        story.append(_p("4. GTM strategy", H2))
        story.append(_p(strat.get("summary", "")))
        story.append(_p("Ideal customer profiles", H3))
        for icp in strat.get("icps", []):
            story.append(KeepTogether([
                _p(f"{icp.get('rank')}. {icp.get('name')}", ParagraphStyle("ib", parent=BODY, fontName="Helvetica-Bold")),
                _p(icp.get("why", "")),
                _p(f"Urgency: {icp.get('urgency')} · Reachability: {icp.get('reachability')} · Budget: {icp.get('budget')}", SMALL),
                _p(f"Triggers: {', '.join(icp.get('triggers', []))}", SMALL),
                _p(f"Sources: {', '.join(icp.get('citations', []))}", SMALL), Spacer(1, 4)]))
        story.append(_p("Personas", H3))
        for p in strat.get("personas", []):
            story.append(_p(f"{p.get('title')}: {p.get('what_they_care_about', '')} Pains: {', '.join(p.get('pains', []))}"))
        story.append(_p("Positioning", H3))
        story.append(_p(strat.get("positioning", "")))
        story.append(_p("Messaging", H3))
        story += _bullets(strat.get("messaging"))
        story.append(_p("Channels", H3))
        story += _bullets([f"{c.get('priority')}. {c.get('channel')}: {c.get('why')}" for c in strat.get("channels", [])])
        story.append(_p("7-day plan", H3))
        story.append(_table([["Day", "Task"]] + [[d.get("day"), d.get("task")] for d in strat.get("seven_day_plan", [])],
                            [15 * mm, W - 15 * mm]))
        story.append(_p("Assumptions to test", H3))
        story += _bullets(strat.get("assumptions_to_test"))

    # 5. Competitors
    comps = session.get("competitors")
    if comps:
        story.append(_p("5. Competitor intelligence", H2))
        for c in comps:
            story.append(_p(f"{c.get('competitor', {}).get('name')} (overlap {c.get('overlap_score')})", H3))
            story.append(_p(c.get("why_competitor", "")))
            for s in c.get("signals", []):
                story.append(_p(f"• {s.get('date')} {s.get('type')}: {s.get('summary')}. {s.get('implication', '')} [{s.get('url')}]", SMALL))
            if c.get("signals_dropped"):
                story.append(_p(f"{c['signals_dropped']} signal(s) dropped for missing URL or date.", SMALL))
            story.append(_p(f"Counter-move: {c.get('counter_move', '')}"))

    # 6. Leads and drafts
    leads = session.get("leads") or []
    drafts = session.get("drafts") or []
    if leads:
        story.append(PageBreak())
        story.append(_p("6. Leads and scores", H2))
        story.append(_p("Lead origin is shown per row. 'sample_demo' rows are fictional demo data. Emails come from your CSV, never from the model.", SMALL))
        rows = [["Score", "Company", "Contact", "Email (status)", "Origin", "Notes"]]
        for l in leads:
            rows.append([l["score"]["total"], l["company"]["name"], f"{l['contact']['name']}, {l['contact']['title']}",
                         f"{l['contact'].get('email') or 'none'} ({l['contact']['email_status']})", l["origin"],
                         "; ".join(l["score"]["notes"]) or "sendable"])
        story.append(_table(rows, [12 * mm, 32 * mm, 38 * mm, 42 * mm, 20 * mm, W - 144 * mm]))
        story.append(_p("7. Outreach drafts", H2))
        story.append(_p("Approve-first: nothing has been sent. Status shows whether you approved each sequence.", SMALL))
        for d, l in zip(drafts, leads):
            story.append(_p(f"{l['contact']['name']} at {l['company']['name']} · {d['status']}"
                            f"{'' if d['sendable'] else ' · blocked: no verified email'}", H3))
            for e in d["emails"]:
                story.append(KeepTogether([_p(f"Day {e['day']}: {e['subject']}", ParagraphStyle("sb", parent=BODY, fontName="Helvetica-Bold")),
                                           _p(e["body"], SMALL), Spacer(1, 4)]))

    story.append(_p("Sources", H2))
    story += _bullets(packet.get("sources") or ["(none)"], SMALL)

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                      title=f"GTM report: {intake.get('company_name', '')}").build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()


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
