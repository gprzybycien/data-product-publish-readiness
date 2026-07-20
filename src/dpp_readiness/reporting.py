"""Human-readable reports, issue previews and non-executing patch proposals."""

from __future__ import annotations

from typing import Any


def _table_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _glossary_lines(report: dict[str, Any]) -> list[str]:
    glossary = report.get("business_glossary_checks") or {}
    summary = glossary.get("summary") or {}
    lines = [
        "## Business Glossary checks",
        "",
        glossary.get("scope", "No Business Glossary check details were recorded."),
        (
            "Evidence source: asset semantic metadata plus canonical artifact resolution "
            "via `POST /v3/search`."
        ),
        "",
        (
            f"Assets checked: **{summary.get('assets_checked', 0)}**; "
            f"business terms: **{summary.get('business_terms', 0)}**; "
            f"classifications: **{summary.get('classifications', 0)}**; "
            f"verified: **{summary.get('verified', 0)}**; "
            f"ambiguous: **{summary.get('ambiguous', 0)}**; "
            f"not found: **{summary.get('not_found', 0)}**."
        ),
        "",
        "| Asset | Asset ID | Artifact type | Name | Artifact ID | Canonical resolution |",
        "|---|---|---|---|---|---|",
    ]
    rows = 0
    for asset in glossary.get("assets", []):
        asset_label = _table_cell(
            asset.get("asset_name") or asset.get("asset_id") or "Unknown asset"
        )
        asset_id = _table_cell(asset.get("asset_id") or "missing")
        assignments = asset.get("assignments") or []
        if not assignments:
            lines.append(
                f"| {asset_label} | `{asset_id}` | — | No assignments found | — | not checked |"
            )
            rows += 1
            continue
        for item in assignments:
            artifact_type = _table_cell(
                str(item.get("type", "unknown")).replace("_", " ")
            )
            artifact_name = _table_cell(item.get("name") or "Unnamed")
            artifact_id = _table_cell(item.get("id") or "missing")
            resolution = _table_cell(item.get("canonical_resolution") or "unknown")
            lines.append(
                f"| {asset_label} | `{asset_id}` | {artifact_type} | {artifact_name} | "
                f"`{artifact_id}` | {resolution} |"
            )
            rows += 1
    if not rows:
        lines.append("| No product assets found | — | — | — | — | not checked |")
    lines.extend(["", f"_Scope note: {glossary.get('limitation', 'Not supplied')}_", ""])
    return lines


def render_report(report: dict[str, Any]) -> str:
    product = report["product"]
    context = report["assessment_context"]
    lines = [
        f"# Publication-readiness assessment: {product.get('name') or 'Unnamed product'}",
        "",
        f"**Decision:** `{report['decision']}`  ",
        f"**Version ID:** `{product.get('version_id')}`  ",
        f"**Taxonomy:** `{report['taxonomy_version']}`  ",
        f"**Evidence SHA-256:** `{report['evidence_sha256']}`",
        "",
        "## Assessment context",
        "",
        f"- Consumer: {context.get('consumer', 'Not supplied')}",
        f"- Business task: {context.get('task', 'Not supplied')}",
        f"- Criticality: {context.get('criticality', 'Not supplied')}",
        "",
        "## Findings",
        "",
    ]
    if not report["findings"]:
        lines.append("No readiness gaps were detected by the v1.0 taxonomy.")
    for finding in report["findings"]:
        lines.extend(
            [
                f"### [{finding['severity'].upper()}] {finding['code']}: {finding['title']}",
                "",
                f"- Observed: {finding['observed']}",
                f"- Expected: {finding['expected']}",
                f"- Evidence: `{finding['evidence_path']}`",
                f"- Suggested owner role: {finding['remediation_role']}",
                "",
            ]
        )
    if report["evidence_gaps"]:
        lines.extend(["## Evidence gaps", ""])
        for gap in report["evidence_gaps"]:
            lines.append(
                f"- `{gap.get('stage', 'unknown')}`: {gap.get('message', 'Unknown error')}"
            )
        lines.append("")
    lines.extend(_glossary_lines(report))
    lines.extend(
        [
            "## Limitations",
            "",
            *[f"- {item}" for item in report["limitations"]],
            "",
        ]
    )
    return "\n".join(lines)


def render_issue(report: dict[str, Any]) -> tuple[str, str]:
    product = report["product"]
    name = product.get("name") or "Unnamed product"
    title = f"[Data product readiness] {name}: {report['decision']}"
    context = report["assessment_context"]
    blockers = [item for item in report["findings"] if item["severity"] == "blocker"]
    warnings = [item for item in report["findings"] if item["severity"] == "warning"]
    lines = [
        "## Readiness decision",
        "",
        f"**{report['decision']}** for draft `{product.get('version_id')}`.",
        "",
        f"Evidence SHA-256: `{report['evidence_sha256']}`  ",
        f"Consumer: {context.get('consumer', 'Not supplied')}  ",
        f"Business task: {context.get('task', 'Not supplied')}  ",
        f"Criticality: {context.get('criticality', 'Not supplied')}",
        "",
        "## Blocking findings",
        "",
    ]
    lines.extend(
        [
            f"- **{item['code']}** — {item['observed']} Owner role: {item['remediation_role']}."
            for item in blockers
        ]
        or ["- None detected."]
    )
    lines.extend(["", "## Warnings", ""])
    lines.extend(
        [
            f"- **{item['code']}** — {item['observed']} Owner role: {item['remediation_role']}."
            for item in warnings
        ]
        or ["- None detected."]
    )
    lines.extend(["", *_glossary_lines(report)])
    if report["evidence_gaps"]:
        lines.extend(["", "## Missing evidence", ""])
        lines.extend(
            f"- `{gap.get('stage', 'unknown')}` — {gap.get('message', 'Unknown error')}"
            for gap in report["evidence_gaps"]
        )
    lines.extend(
        [
            "",
            "## Acceptance criteria",
            "",
            "- [ ] Resolve or explicitly accept each blocker.",
            "- [ ] Confirm the IBM glossary assignments with the data steward.",
            "- [ ] Re-run the assessment and attach the new evidence snapshot.",
            "- [ ] Obtain human approval before marketplace publication.",
            "",
            "_Generated from read-only IBM REST evidence using taxonomy "
            f"{report['taxonomy_version']}. No IBM resource was modified._",
        ]
    )
    return title, "\n".join(lines) + "\n"


def propose_patch(report: dict[str, Any]) -> dict[str, Any]:
    changes = []
    mapping = {
        "PURPOSE_UNCLEAR": ("draft.metadata.description", "replace", "<OWNER-PROVIDED PURPOSE>"),
        "OWNER_MISSING": ("draft.metadata.owner", "replace", "<ACCOUNTABLE OWNER ID>"),
        "BUSINESS_TERM_MISSING": ("asset.business_terms", "add", ["<APPROVED TERM ID>"]),
        "CLASSIFICATION_MISSING": (
            "asset.classifications",
            "add",
            ["<APPROVED CLASSIFICATION ID>"],
        ),
        "CONTRACT_MISSING": ("draft.contract", "attach", "<APPROVED ODCS V3 CONTRACT>"),
        "DQ_EVIDENCE_MISSING": (
            "draft.contract.quality",
            "add",
            "<MEASURABLE QUALITY COMMITMENTS>",
        ),
        "DELIVERY_NOT_CONFIGURED": (
            "draft.parts[].delivery_method",
            "configure",
            "<SUPPORTED DELIVERY METHOD>",
        ),
        "SAMPLE_USAGE_MISSING": (
            "draft.contract.usage",
            "add",
            "<INTENDED USES AND LIMITATIONS>",
        ),
    }
    for finding in report["findings"]:
        if finding["code"] not in mapping:
            continue
        target, action, proposed_value = mapping[finding["code"]]
        changes.append(
            {
                "finding": finding["code"],
                "target": target,
                "action": action,
                "proposed_value": proposed_value,
                "owner_role": finding["remediation_role"],
                "approval_required": True,
            }
        )
    return {
        "schema_version": "1.0",
        "mode": "PROPOSE_PATCH",
        "executable": False,
        "data_product_version_id": report["product"].get("version_id"),
        "changes": changes,
        "notice": "This proposal is not an IBM API payload and cannot modify the draft.",
    }
