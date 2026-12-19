"""Pure unit tests of lead scoring and CSV import (no server, no network)."""
import os
from datetime import date

os.environ["GTM_MOCK"] = "1"

from app import leads as L  # noqa: E402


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
