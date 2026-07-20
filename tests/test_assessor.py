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
    assert "## Business Glossary checks" in body
    assert "No assignments found" in body
    assert "canonical resolvability only" in body
    assert patch["executable"] is False


def test_issue_identifies_each_checked_glossary_assignment():
    evidence = json.loads(FIXTURE.read_text(encoding="utf-8"))
    asset = evidence["assets"][0]
    asset["semantics"] = {
        "terms": [{"id": "term-123", "name": "Customer", "type": "business_term"}],
        "classifications": [
            {"id": "class-456", "name": "Personal data", "type": "classification"}
        ],
    }
    asset["governance_artifacts"] = [
        {
            "id": "term-123",
            "name": "Customer",
            "type": "business_term",
            "matches": [{"artifact_id": "term-123"}],
            "ambiguous": False,
        },
        {
            "id": "class-456",
            "name": "Personal data",
            "type": "classification",
            "matches": [],
            "ambiguous": True,
        },
    ]

    report = assess_evidence(evidence, {"consumer": "Ops", "task": "Triage", "criticality": "Low"})
    _, body = render_issue(report)

    assert report["business_glossary_checks"]["summary"] == {
        "assets_checked": 1,
        "business_terms": 1,
        "classifications": 1,
        "verified": 1,
        "ambiguous": 0,
        "not_found": 1,
    }
    assert (
        "| order_fulfilment_daily | `asset-1` | business term | Customer | "
        "`term-123` | verified |"
    ) in body
    assert (
        "| order_fulfilment_daily | `asset-1` | classification | Personal data | "
        "`class-456` | not_found |"
    ) in body
