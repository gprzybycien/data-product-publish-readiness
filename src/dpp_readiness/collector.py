"""Evidence collection for one Data Product Hub draft."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from dpp_readiness.client import ApiError, ContractNotAttached, WDIClient, WDIError


class SelectionError(WDIError):
    """Raised when a query does not identify exactly one draft."""


def _draft_name(row: dict[str, Any]) -> str:
    return str(row.get("metadata", {}).get("name", ""))


def select_draft(rows: list[dict], name: str | None, version_id: str | None) -> dict:
    if version_id:
        matches = [
            row for row in rows if str(row.get("artifact_id", "")).split("@")[0] == version_id
        ]
    else:
        exact = [row for row in rows if _draft_name(row).casefold() == (name or "").casefold()]
        matches = exact if exact else rows
    if len(matches) != 1:
        candidates = [
            {"name": _draft_name(row), "version_id": row.get("artifact_id")} for row in matches[:10]
        ]
        raise SelectionError(
            f"Expected exactly one draft, found {len(matches)}. Candidates: {candidates}"
        )
    return matches[0]


def _extract_parts(draft: dict[str, Any]) -> list[dict]:
    candidates = [
        draft.get("entity", {}).get("data_product_version", {}).get("parts_out"),
        draft.get("data_product_version", {}).get("parts_out"),
        draft.get("parts_out"),
    ]
    for value in candidates:
        if isinstance(value, list):
            return [part for part in value if isinstance(part, dict)]
    return []


def _first_value(value: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        candidate = value.get(key)
        if candidate:
            return str(candidate)
    return None


def _asset_locator(part: dict[str, Any], default_catalog_id: str) -> tuple[str | None, str]:
    nested = part.get("asset") if isinstance(part.get("asset"), dict) else {}
    asset_id = _first_value(part, ("asset_id", "artifact_id", "id")) or _first_value(
        nested, ("asset_id", "artifact_id", "id")
    )
    catalog_id = _first_value(part, ("catalog_id", "container_id")) or _first_value(
        nested, ("catalog_id", "container_id")
    )
    return asset_id, catalog_id or default_catalog_id


def collect_evidence(
    client: WDIClient,
    *,
    name: str | None = None,
    version_id: str | None = None,
) -> dict[str, Any]:
    if bool(name) == bool(version_id):
        raise SelectionError("Provide exactly one of name or version_id")

    catalog_id = client.get_default_hub_catalog_id()
    rows = client.search_drafts(name or "*", catalog_id)
    selected = select_draft(rows, name, version_id)
    selected_version_id = str(selected.get("artifact_id", "")).split("@")[0]
    if not selected_version_id:
        raise SelectionError("Selected draft did not contain artifact_id")

    draft = client.get_draft(selected_version_id, catalog_id)
    errors: list[dict[str, Any]] = []
    try:
        contract = client.get_draft_contract(selected_version_id, catalog_id, draft)
    except ContractNotAttached:
        contract = None
    except WDIError as exc:
        contract = None
        errors.append(
            {
                "stage": "contract",
                "type": type(exc).__name__,
                "message": str(exc),
                "status_code": getattr(exc, "status_code", None),
            }
        )

    collected_assets: list[dict[str, Any]] = []
    for index, part in enumerate(_extract_parts(draft)):
        asset_id, asset_catalog_id = _asset_locator(part, catalog_id)
        record: dict[str, Any] = {
            "part_index": index,
            "part": part,
            "asset_id": asset_id,
            "catalog_id": asset_catalog_id,
            "details": None,
            "semantics": {"terms": [], "classifications": []},
            "governance_artifacts": [],
        }
        if not asset_id:
            errors.append(
                {
                    "stage": "asset_locator",
                    "part_index": index,
                    "message": "Could not determine asset ID from data-product part",
                }
            )
            collected_assets.append(record)
            continue
        try:
            record["details"] = client.get_asset(asset_id, asset_catalog_id)
            record["semantics"] = client.get_asset_semantics(asset_id, asset_catalog_id)
            artifacts = record["semantics"]["terms"] + record["semantics"]["classifications"]
            record["governance_artifacts"] = [
                {
                    **artifact,
                    **client.explain_governance_artifact(
                        artifact["name"], artifact_id=artifact["id"]
                    ),
                }
                for artifact in artifacts
            ]
        except (ApiError, WDIError) as exc:
            errors.append(
                {
                    "stage": "asset_evidence",
                    "asset_id": asset_id,
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "status_code": getattr(exc, "status_code", None),
                }
            )
        collected_assets.append(record)

    return {
        "schema_version": "1.0",
        "retrieved_at": datetime.now(UTC).isoformat(),
        "collection_status": "partial" if errors else "complete",
        "catalog_id": catalog_id,
        "data_product_version_id": selected_version_id,
        "search_result": selected,
        "draft": draft,
        "contract": contract,
        "assets": collected_assets,
        "api_errors": errors,
    }
