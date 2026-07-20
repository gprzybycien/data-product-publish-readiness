"""Deterministic publication-readiness assessment."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any


def load_taxonomy(path: str | Path | None = None) -> dict[str, Any]:
    source = Path(path) if path else files("dpp_readiness").joinpath("readiness_taxonomy.json")
    with source.open(encoding="utf-8") as handle:
        return json.load(handle)


def _walk(value: Any):
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _contains_key_fragment(value: Any, fragments: tuple[str, ...]) -> bool:
    for node in _walk(value):
        if isinstance(node, dict):
            for key in node:
                normalized = str(key).casefold().replace("_", "")
                if any(fragment in normalized for fragment in fragments):
                    return True
    return False


def _first_nonempty(value: dict[str, Any], paths: list[tuple[str, ...]]) -> Any:
    for path in paths:
        current: Any = value
        for key in path:
            if not isinstance(current, dict):
                current = None
                break
            current = current.get(key)
        if current not in (None, "", [], {}):
            return current
    return None


def _glossary_checks(assets: list[dict[str, Any]]) -> dict[str, Any]:
    checked_assets: list[dict[str, Any]] = []
    totals = {
        "assets_checked": len(assets),
        "business_terms": 0,
        "classifications": 0,
        "verified": 0,
        "ambiguous": 0,
        "not_found": 0,
    }

    for asset in assets:
        details = asset.get("details") or {}
        asset_name = _first_nonempty(
            details,
            [("metadata", "name"), ("entity", "assets", "name")],
        )
        resolved = {
            (item.get("type"), item.get("id")): item
            for item in asset.get("governance_artifacts", [])
        }
        assignments: list[dict[str, Any]] = []
        semantics = asset.get("semantics", {})
        for artifact_type, collection, total_key in (
            ("business_term", semantics.get("terms", []), "business_terms"),
            ("classification", semantics.get("classifications", []), "classifications"),
        ):
            for artifact in collection:
                totals[total_key] += 1
                resolution = resolved.get((artifact_type, artifact.get("id")), {})
                matches = resolution.get("matches") or []
                if not resolution:
                    status = "not_found"
                elif not resolution.get("ambiguous"):
                    status = "verified"
                elif matches:
                    status = "ambiguous"
                else:
                    status = "not_found"
                totals[status] += 1
                assignments.append(
                    {
                        "type": artifact_type,
                        "name": artifact.get("name"),
                        "id": artifact.get("id"),
                        "canonical_resolution": status,
                        "match_count": len(matches),
                    }
                )
        checked_assets.append(
            {
                "asset_id": asset.get("asset_id"),
                "asset_name": asset_name,
                "catalog_id": asset.get("catalog_id"),
                "assignments": assignments,
            }
        )

    return {
        "scope": (
            "Assigned IBM business terms and classifications were read from each product "
            "asset and resolved against IBM Global Search by exact name and artifact ID."
        ),
        "limitation": (
            "This verifies assignment and canonical resolvability only; it does not confirm "
            "that a term is approved, semantically correct for the use case, or required by "
            "enterprise policy."
        ),
        "summary": totals,
        "assets": checked_assets,
    }


def assess_evidence(
    evidence: dict[str, Any],
    context: dict[str, str],
    taxonomy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    taxonomy = taxonomy or load_taxonomy()
    rules = taxonomy["rules"]
    draft = evidence.get("draft") or {}
    assets = evidence.get("assets") or []
    contract = evidence.get("contract")
    metadata = draft.get("metadata", {})
    dpv = draft.get("entity", {}).get("data_product_version", {})
    findings: list[dict[str, Any]] = []

    def add(code: str, evidence_path: str, observed: str, expected: str) -> None:
        rule = rules[code]
        findings.append(
            {
                "code": code,
                "title": rule["title"],
                "severity": rule["severity"],
                "remediation_role": rule["remediation_role"],
                "evidence_path": evidence_path,
                "observed": observed,
                "expected": expected,
                "confidence": "high",
            }
        )

    description = _first_nonempty(
        draft,
        [
            ("metadata", "description"),
            ("entity", "data_product_version", "description"),
        ],
    )
    if not isinstance(description, str) or len(description.strip()) < 30:
        add(
            "PURPOSE_UNCLEAR",
            "/draft/metadata/description",
            "Description is absent or too short to explain the product's business purpose.",
            "Describe the consumer, business decision and intended outcome.",
        )

    owner = _first_nonempty(
        draft,
        [
            ("metadata", "owner"),
            ("metadata", "owner_id"),
            ("entity", "data_product_version", "owner"),
            ("entity", "data_product_version", "owner_id"),
        ],
    )
    if not owner:
        add(
            "OWNER_MISSING",
            "/draft/metadata/owner",
            "No accountable owner was found in the draft metadata.",
            "Identify an accountable data-product owner.",
        )

    terms = [term for asset in assets for term in asset.get("semantics", {}).get("terms", [])]
    classifications = [
        item for asset in assets for item in asset.get("semantics", {}).get("classifications", [])
    ]
    if not terms:
        add(
            "BUSINESS_TERM_MISSING",
            "/assets/*/semantics/terms",
            "No IBM business terms are attached to the product assets.",
            "Attach approved business terms for the principal business concepts.",
        )

    ambiguous = [
        artifact
        for asset in assets
        for artifact in asset.get("governance_artifacts", [])
        if artifact.get("ambiguous")
    ]
    if ambiguous:
        add(
            "SEMANTIC_DEFINITION_CONFLICT",
            "/assets/*/governance_artifacts",
            f"{len(ambiguous)} attached artifact(s) could not be resolved uniquely.",
            "Resolve every assignment to one canonical, approved governance artifact.",
        )

    if not classifications:
        add(
            "CLASSIFICATION_MISSING",
            "/assets/*/semantics/classifications",
            "No classifications are attached to the product assets.",
            "Confirm sensitivity and attach applicable IBM classifications.",
        )

    if not contract:
        add(
            "CONTRACT_MISSING",
            "/contract",
            "No readable ODCS v3 contract was collected.",
            "Attach and complete an ODCS data contract before publication.",
        )
    else:
        if not _contains_key_fragment(contract, ("quality", "slo", "servicel", "test")):
            add(
                "DQ_EVIDENCE_MISSING",
                "/contract",
                "The contract contains no recognizable quality, SLO or test commitment.",
                "Document measurable quality expectations and evidence.",
            )
        if not _contains_key_fragment(contract, ("usage", "usecase", "purpose", "limitation")):
            add(
                "SAMPLE_USAGE_MISSING",
                "/contract",
                "The contract contains no recognizable usage guidance or limitation.",
                "Describe intended uses, example usage and important limitations.",
            )

    parts = [asset.get("part", {}) for asset in assets]
    if not parts or any(
        not _contains_key_fragment(part, ("deliverymethod", "deliveryoption")) for part in parts
    ):
        add(
            "DELIVERY_NOT_CONFIGURED",
            "/assets/*/part",
            "At least one product part has no recognizable delivery method.",
            "Configure and validate a delivery method for every product part.",
        )

    blockers = sum(item["severity"] == "blocker" for item in findings)
    warnings = sum(item["severity"] == "warning" for item in findings)
    evidence_sha256 = hashlib.sha256(
        json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if evidence.get("collection_status") != "complete":
        decision = "INSUFFICIENT_EVIDENCE"
    elif blockers:
        decision = "BLOCKED"
    elif warnings:
        decision = "READY_WITH_CONDITIONS"
    else:
        decision = "READY"

    return {
        "schema_version": "1.0",
        "taxonomy_version": taxonomy["taxonomy_version"],
        "evidence_sha256": evidence_sha256,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "decision": decision,
        "summary": {"blockers": blockers, "warnings": warnings, "findings": len(findings)},
        "product": {
            "name": metadata.get("name")
            or evidence.get("search_result", {}).get("metadata", {}).get("name"),
            "description": description,
            "version_id": evidence.get("data_product_version_id"),
            "catalog_id": evidence.get("catalog_id"),
            "state": dpv.get("state", "draft"),
        },
        "assessment_context": context,
        "business_glossary_checks": _glossary_checks(assets),
        "findings": findings,
        "evidence_gaps": evidence.get("api_errors", []),
        "limitations": [
            "Rules are deterministic publication-readiness heuristics, not IBM product policy.",
            "Semantic conflicts are reported only when attached artifacts cannot be "
            "resolved uniquely.",
            "No source data, contract test execution or marketplace usage telemetry is "
            "inspected in v1.0.",
        ],
    }
