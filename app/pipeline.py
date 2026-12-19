"""LLM stages S2-S8. Each stage builds a prompt, calls Gemini for JSON, and validates in code."""
from __future__ import annotations

import json
from datetime import date

from . import leads as L
from .llm import LLMError, generate_json

PROFILE_FIELDS = ["company_name", "business_model", "product_layer", "vertical", "sales_motion", "economic_buyer",
                  "end_user", "pricing_model", "acv_band", "stage", "traction", "pain", "value_prop"]
LOW_CONFIDENCE = 0.7

SYSTEM = ("You are the Head of GTM for an early-stage startup. Be specific and blunt. Use only the facts given. "
          "Never invent customers, metrics, funding, or quotes. If unknown, say unknown and lower confidence. "
          "Always answer with JSON only.")


def _sources_block(intake: dict) -> str:
    parts = [f"COMPANY NAME (founder): {intake.get('company_name','')}",
             f"GOAL (founder): {intake.get('goal','')}",
             f"TARGET PREFERENCES (founder): {intake.get('target_preferences','')}",
             f"KNOWN COMPETITORS (founder): {intake.get('competitors','')}",
             f"PITCH TEXT (founder): {intake.get('pitch_text','')[:6000]}"]
    for p in intake.get("site", {}).get("pages", []):
        parts.append(f"WEBSITE PAGE {p['url']}:\n{p['text'][:4000]}")
    deck = intake.get("deck") or {}
    for s in deck.get("slides", []):
        if s["text"]:
            parts.append(f"DECK deck:slide-{s['slide']}: {s['text'][:1500]}")
    if deck.get("images"):
        parts.append("DECK IMAGE SLIDES attached as images, in this order: "
                     + ", ".join(im["label"] for im in deck["images"]) + ". Read them and cite them by that label.")
    return "\n\n".join(parts)[:60000]


# ---- S2 intent classification -------------------------------------------------------------------
def classify(intake: dict) -> dict:
    prompt = f"""Classify this startup. Return a JSON object with exactly these keys: {PROFILE_FIELDS}.
Each value is an object {{"value": string, "confidence": number 0-1, "evidence": string, "source": "website"|"deck"|"founder"|"inferred"}}.
evidence must be the exact page URL, "deck:slide-N", or "founder" that supports the value.
Allowed values: business_model in [B2B,B2C,B2B2C,D2C,marketplace,B2G]; product_layer in [vertical_saas,horizontal_saas,api_devtool,data_infra,fintech_infra,hardware_software,services_led,marketplace];
sales_motion in [product_led,sales_led,hybrid,partner]; acv_band in ["<1k","1k-10k","10k-50k",">50k"]; stage in [idea,pre_revenue,early_revenue,scaling].
Also add "competitors_mentioned": list of competitor names found in the sources.

SOURCES:
{_sources_block(intake)}"""
    data, _ = generate_json("S2_classify", prompt, SYSTEM, images=(intake.get("deck") or {}).get("images"))
    if not isinstance(data, dict):
        raise LLMError("S2: expected a JSON object")
    profile = {}
    for f in PROFILE_FIELDS:
        v = data.get(f) if isinstance(data.get(f), dict) else {}
        try:
            conf = max(0.0, min(1.0, float(v.get("confidence", 0))))
        except (TypeError, ValueError):
            conf = 0.0
        profile[f] = {"value": str(v.get("value", "unknown")), "confidence": conf,
                      "evidence": str(v.get("evidence", "")), "source": v.get("source", "inferred")}
    if intake.get("company_name"):
        profile["company_name"] = {"value": intake["company_name"], "confidence": 1.0, "evidence": "founder", "source": "founder"}
    profile["competitors_mentioned"] = [str(c) for c in data.get("competitors_mentioned", []) if c][:10]
    return profile


# ---- S3 adaptive questions ----------------------------------------------------------------------
QUESTION_BANK = {
    "B2B": ["ACV / deal size", "economic buyer title", "sales cycle length", "integration dependencies", "current paying customers"],
    "B2C": ["CAC tolerance", "acquisition channels tried", "purchase frequency", "retention"],
    "marketplace": ["which side is supply-constrained", "take rate", "liquidity per region"],
}


def questions(profile: dict) -> list[dict]:
    low = [f for f in PROFILE_FIELDS if profile.get(f, {}).get("confidence", 0) < LOW_CONFIDENCE]
    model = profile.get("business_model", {}).get("value", "B2B")
    bank = QUESTION_BANK.get(model, QUESTION_BANK["B2B"])
    prompt = f"""Write 5 to 10 follow-up questions for the founder. Prioritise these low-confidence fields: {low}.
Intent-specific topics for a {model} company: {bank}.
Return a JSON array; each item: {{"id": "Q1", "text": string, "type": "single_choice"|"multi_choice"|"short_text"|"number",
"options": [strings, only for choice types], "fills_field": one of {PROFILE_FIELDS + ['other']}, "why_asked": string}}.

PROFILE:
{json.dumps(profile, indent=1)}"""
    data, _ = generate_json("S3_questions", prompt, SYSTEM)
    if isinstance(data, dict):
        data = data.get("questions", [])
    out = []
    for i, q in enumerate(data[:10] if isinstance(data, list) else [], 1):
        if not isinstance(q, dict) or not q.get("text"):
            continue
        qtype = q.get("type") if q.get("type") in ("single_choice", "multi_choice", "short_text", "number") else "short_text"
        out.append({"id": f"Q{i}", "text": str(q["text"]), "type": qtype,
                    "options": [str(o) for o in q.get("options", [])] if qtype.endswith("choice") else [],
                    "fills_field": str(q.get("fills_field", "other")), "why_asked": str(q.get("why_asked", ""))})
    if not out:
        raise LLMError("No follow-up questions returned")
    return out


def build_context_packet(intake: dict, profile: dict, qs: list[dict], answers: dict) -> dict:
    """FR-B4: founder answers override inferred values and are marked source=founder."""
    merged = json.loads(json.dumps(profile))
    answered = []
    for q in qs:
        a = answers.get(q["id"])
        if a in (None, "", []):
            continue
        val = ", ".join(a) if isinstance(a, list) else str(a)
        answered.append({"id": q["id"], "question": q["text"], "answer": val})
        if q["fills_field"] in merged and isinstance(merged[q["fills_field"]], dict):
            merged[q["fills_field"]] = {"value": val, "confidence": 1.0, "evidence": f"answer:{q['id']}", "source": "founder"}
    return {
        "version": 1,
        "profile": merged,
        "answers": answered,
        "founder_inputs": {k: intake.get(k, "") for k in ("company_name", "website_url", "goal", "target_preferences", "competitors")},
        "sources": [p["url"] for p in intake.get("site", {}).get("pages", [])]
                   + ([f"deck:{intake['deck']['filename']}"] if intake.get("deck") else []),
    }


# ---- S4 strategy --------------------------------------------------------------------------------
def strategy(packet: dict) -> dict:
    prompt = f"""Write the GTM strategy from this Context Packet. Return JSON:
{{"summary": string,
 "icps": [{{"rank": 1, "name": string, "why": string, "urgency": string, "reachability": string, "budget": string, "triggers": [string], "citations": [string]}}] (2-3 items),
 "personas": [{{"title": string, "pains": [string], "what_they_care_about": string}}],
 "positioning": string, "messaging": [string], "channels": [{{"channel": string, "why": string, "priority": integer}}],
 "seven_day_plan": [{{"day": integer, "task": string}}], "assumptions_to_test": [string]}}
Each citation must be a source URL, "deck:slide-N", or "answer:Q-ID" taken from the packet.

CONTEXT PACKET:
{json.dumps(packet, indent=1)[:40000]}"""
    data, _ = generate_json("S4_strategy", prompt, SYSTEM)
    if not isinstance(data, dict) or not data.get("icps"):
        raise LLMError("S4: strategy missing ICPs")
    return data


# ---- S6 scoring ---------------------------------------------------------------------------------
def score_leads(packet: dict, strat: dict, leads: list[dict]) -> list[dict]:
    if not leads:
        return []
    slim = [{"i": i, "company": l["company"], "title": l["contact"]["title"], "email_status": l["contact"]["email_status"],
             "has_linkedin": bool(l["contact"].get("linkedin_url")), "signals": l["signals"]} for i, l in enumerate(leads)]
    prompt = f"""Score each lead against the ICPs and personas. For each lead return sub-scores 0-1 with a one-line evidence (max 160 chars):
icp_fit, persona_fit, timing (recency/strength of signal; today is {date.today().isoformat()}), pain_match, reachability.
Return a JSON array: [{{"i": integer, "icp_fit": {{"score": n, "evidence": s}}, "persona_fit": {{...}}, "timing": {{...}}, "pain_match": {{...}}, "reachability": {{...}}, "best_icp": string}}].

ICPS: {json.dumps(strat.get('icps', []))[:6000]}
PERSONAS: {json.dumps(strat.get('personas', []))[:3000]}
PRODUCT: {packet['profile'].get('value_prop', {}).get('value', '')}
LEADS: {json.dumps(slim)}"""
    data, _ = generate_json("S6_score", prompt, SYSTEM)
    by_i = {d.get("i"): d for d in (data if isinstance(data, list) else []) if isinstance(d, dict)}
    out = []
    for i, lead in enumerate(leads):
        sub = by_i.get(i, {})
        out.append({**lead, "score": L.compute_score(lead, sub), "best_icp": sub.get("best_icp", "")})
    out.sort(key=lambda l: l["score"]["total"], reverse=True)
    return out


# ---- S7 drafting --------------------------------------------------------------------------------
def footer(sender: dict) -> str:
    """Compliance footer added in code so it can't be dropped by the model (FR-F4)."""
    addr = sender.get("postal_address") or "[POSTAL ADDRESS REQUIRED BEFORE SENDING]"
    unsub = f"mailto:{sender.get('email','')}?subject=unsubscribe" if sender.get("email") else "[UNSUBSCRIBE LINK]"
    return (f"\n\n--\n{sender.get('name','')}, {sender.get('title','')} at {sender.get('company','')}\n{addr}\n"
            f"This email was drafted with AI assistance and reviewed by {sender.get('name') or 'the sender'} before sending.\n"
            f"Not interested? Reply \"unsubscribe\" or use {unsub} and you won't hear from us again.")


def draft_sequences(packet: dict, strat: dict, leads: list[dict], sender: dict) -> list[dict]:
    if not leads:
        return []
    slim = [{"i": i, "company": l["company"]["name"], "industry": l["company"]["industry"], "contact_name": l["contact"]["name"],
             "title": l["contact"]["title"], "signals": l["signals"], "best_icp": l.get("best_icp", "")} for i, l in enumerate(leads)]
    prompt = f"""Write a 3-touch cold email sequence (day 0, day 3, day 7) for each lead, from {sender.get('name')} at {sender.get('company')}.
Rules: under 120 words per email; reference the lead's own signal with its fact only; one clear ask; no invented metrics, customers,
or fake familiarity; no "I hope this finds you well"; plain text; do NOT add a signature or footer.
Return a JSON array: [{{"i": integer, "emails": [{{"day": 0, "subject": string, "body": string}}, {{"day": 3, ...}}, {{"day": 7, ...}}]}}].

POSITIONING: {strat.get('positioning','')}
MESSAGING: {json.dumps(strat.get('messaging', []))}
PRODUCT: {packet['profile'].get('value_prop', {}).get('value', '')}
GOAL: {packet['founder_inputs'].get('goal','')}
LEADS: {json.dumps(slim)}"""
    data, _ = generate_json("S7_draft", prompt, SYSTEM)
    by_i = {d.get("i"): d for d in (data if isinstance(data, list) else []) if isinstance(d, dict)}
    foot = footer(sender)
    out = []
    for i, lead in enumerate(leads):
        emails = []
        for e in by_i.get(i, {}).get("emails", [])[:3]:
            emails.append({"day": int(e.get("day", 0)), "subject": str(e.get("subject", "")),
                           "body": str(e.get("body", "")).strip() + foot})
        out.append({"lead_index": i, "to": lead["contact"].get("email"), "sendable": lead["score"]["sendable"],
                    "status": "pending_approval", "emails": emails})
    return out


# ---- S8 competitor intel (search-grounded) ------------------------------------------------------
def competitors(packet: dict, names: list[str]) -> list[dict]:
    prompt = f"""Using Google Search, research these competitors of {packet['founder_inputs'].get('company_name')}: {names or 'find the top 3'}.
Product: {packet['profile'].get('value_prop', {}).get('value', '')}.
For each, find dated, sourced signals from the last 12 months: hiring surges, acquisitions, CEO/leadership change, funding, launches, pricing changes, new markets, layoffs.
Return ONLY a JSON array: [{{"competitor": {{"name": s, "domain": s}}, "overlap_score": 0-100, "why_competitor": s,
"signals": [{{"type": one of [hiring_surge,acquisition,ceo_change,leadership_change,funding,launch,pricing_change,new_market,layoffs], "summary": s, "date": "YYYY-MM-DD", "url": s, "implication": s}}],
"counter_move": s}}]. Only include signals where you have the real source URL and date."""
    data, _ = generate_json("S8_competitors", prompt, SYSTEM, grounded=True)
    out = []
    for c in data if isinstance(data, list) else []:
        if not isinstance(c, dict):
            continue
        sigs = [s for s in c.get("signals", []) if isinstance(s, dict) and s.get("url", "").startswith("http") and _is_date(s.get("date", ""))]
        dropped = len(c.get("signals", [])) - len(sigs)  # FR-G4: drop unsourced/undated
        out.append({**c, "signals": sigs, "signals_dropped": dropped})
    return out


def _is_date(s: str) -> bool:
    try:
        date.fromisoformat(s)
        return True
    except (TypeError, ValueError):
        return False
