"""Canned outputs for GTM_MOCK=1 (offline demo and tests). Every string says MOCK so it can't be mistaken for analysis."""
from __future__ import annotations

import json
import re


def _lead_count(prompt: str) -> int:
    m = re.search(r"LEADS: (\[.*\])\s*$", prompt, re.S)
    try:
        return len(json.loads(m.group(1))) if m else 0
    except json.JSONDecodeError:
        return 0


def _f(value, conf, ev="mock", src="inferred"):
    return {"value": value, "confidence": conf, "evidence": ev, "source": src}


def respond(stage: str, prompt: str):
    if stage == "S2_classify":
        return {
            "company_name": _f("MOCK Co", 0.9), "business_model": _f("B2B", 0.9), "product_layer": _f("vertical_saas", 0.8),
            "vertical": _f("logistics", 0.6), "sales_motion": _f("sales_led", 0.5), "economic_buyer": _f("VP Operations", 0.5),
            "end_user": _f("operations analyst", 0.6), "pricing_model": _f("per seat", 0.4), "acv_band": _f("10k-50k", 0.4),
            "stage": _f("pre_revenue", 0.6), "traction": _f("unknown", 0.2), "pain": _f("MOCK: manual dispatch planning", 0.7),
            "value_prop": _f("MOCK: automates dispatch planning", 0.8), "competitors_mentioned": ["MOCK Rival"],
        }
    if stage == "S3_questions":
        return [
            {"id": "Q1", "text": "MOCK: What is your typical deal size?", "type": "single_choice",
             "options": ["<1k", "1k-10k", "10k-50k", ">50k"], "fills_field": "acv_band", "why_asked": "low confidence"},
            {"id": "Q2", "text": "MOCK: Who signs the contract?", "type": "short_text", "fills_field": "economic_buyer", "why_asked": "low confidence"},
            {"id": "Q3", "text": "MOCK: How many paying customers today?", "type": "number", "fills_field": "traction", "why_asked": "low confidence"},
            {"id": "Q4", "text": "MOCK: How do you price?", "type": "single_choice", "options": ["per seat", "usage", "flat"],
             "fills_field": "pricing_model", "why_asked": "low confidence"},
            {"id": "Q5", "text": "MOCK: Self-serve or sales-led?", "type": "single_choice", "options": ["product_led", "sales_led", "hybrid"],
             "fills_field": "sales_motion", "why_asked": "low confidence"},
        ]
    if stage == "S4_strategy":
        return {
            "summary": "MOCK strategy summary.",
            "icps": [{"rank": 1, "name": "MOCK mid-size logistics operators", "why": "MOCK", "urgency": "high", "reachability": "medium",
                      "budget": "medium", "triggers": ["hiring ops roles"], "citations": ["answer:Q1"]},
                     {"rank": 2, "name": "MOCK fintech SMBs", "why": "MOCK", "urgency": "medium", "reachability": "high",
                      "budget": "low", "triggers": ["product launch"], "citations": ["deck:slide-1"]}],
            "personas": [{"title": "VP Operations", "pains": ["MOCK pain"], "what_they_care_about": "MOCK"}],
            "positioning": "MOCK positioning.", "messaging": ["MOCK message 1", "MOCK message 2"],
            "channels": [{"channel": "cold email", "why": "MOCK", "priority": 1}],
            "seven_day_plan": [{"day": d, "task": f"MOCK task {d}"} for d in range(1, 8)],
            "assumptions_to_test": ["MOCK assumption"],
        }
    if stage == "S6_score":
        return [{"i": i, **{k: {"score": 0.9 - 0.1 * i, "evidence": "MOCK evidence"}
                            for k in ("icp_fit", "persona_fit", "timing", "pain_match", "reachability")},
                 "best_icp": "MOCK mid-size logistics operators"} for i in range(_lead_count(prompt))]
    if stage == "S7_draft":
        return [{"i": i, "emails": [{"day": d, "subject": f"MOCK subject day {d}", "body": f"MOCK body for lead {i}, day {d}."}
                                    for d in (0, 3, 7)]} for i in range(_lead_count(prompt))]
    if stage == "S8_competitors":
        return [{"competitor": {"name": "MOCK Rival", "domain": "rival.example"}, "overlap_score": 70, "why_competitor": "MOCK",
                 "signals": [{"type": "funding", "summary": "MOCK raised", "date": "2026-10-01", "url": "https://rival.example/news", "implication": "MOCK"},
                             {"type": "launch", "summary": "MOCK unsourced (should be dropped)", "date": "", "url": "", "implication": ""}],
                 "counter_move": "MOCK counter-move"}]
    raise ValueError(f"no mock for {stage}")
