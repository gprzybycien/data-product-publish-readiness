import json
from pathlib import Path

from dpp_readiness.assessor import assess_evidence
from dpp_readiness.reporting import propose_patch, render_issue

FIXTURE = Path(__file__).parent / "fixtures" / "evidence_with_gaps.json"


def test_assessment_blocks_seeded_draft():
    evidence = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report = assess_evidence(
        evidence,
        {
            "consumer": "Regional operations manager",
            "task": "Identify orders likely to miss SLA",
            "criticality": "daily operations",
        },
    )
    codes = {finding["code"] for finding in report["findings"]}
    assert report["decision"] == "BLOCKED"
    assert "PURPOSE_UNCLEAR" in codes
    assert "OWNER_MISSING" in codes
    assert "BUSINESS_TERM_MISSING" in codes
    assert "DELIVERY_NOT_CONFIGURED" in codes
    assert len(report["evidence_sha256"]) == 64


def test_issue_and_patch_are_non_executing():
    evidence = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report = assess_evidence(evidence, {"consumer": "Ops", "task": "Triage", "criticality": "Low"})
    title, body = render_issue(report)
    patch = propose_patch(report)
    assert title.startswith("[Data product readiness]")
    assert "No IBM resource was modified" in body
    assert patch["executable"] is False
