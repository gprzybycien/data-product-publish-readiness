import pytest

from dpp_readiness.client import ContractNotAttached
from dpp_readiness.collector import SelectionError, collect_evidence, select_draft


class StubClient:
    def get_default_hub_catalog_id(self):
        return "catalog-1"

    def search_drafts(self, query, catalog_id):
        return [
            {
                "artifact_id": "draft-1",
                "metadata": {"name": "Orders"},
                "entity": {"data_product_version": {"state": "draft"}},
            }
        ]

    def get_draft(self, version_id, catalog_id):
        return {
            "metadata": {"name": "Orders", "description": "A sufficiently long purpose."},
            "entity": {
                "data_product_version": {
                    "state": "draft",
                    "parts_out": [
                        {
                            "asset_id": "asset-1",
                            "catalog_id": "catalog-1",
                            "delivery_methods": ["download"],
                        }
                    ],
                }
            },
        }

    def get_draft_contract(self, version_id, catalog_id, draft):
        raise ContractNotAttached("Draft does not reference contract terms")

    def get_asset(self, asset_id, catalog_id):
        return {"metadata": {"name": "orders"}}

    def get_asset_semantics(self, asset_id, catalog_id):
        return {"terms": [], "classifications": []}

    def explain_governance_artifact(self, name, artifact_id=None):
        raise AssertionError("No governance artifacts were returned")


def test_missing_contract_is_readiness_evidence_not_collection_failure():
    evidence = collect_evidence(StubClient(), name="Orders")
    assert evidence["contract"] is None
    assert evidence["collection_status"] == "complete"
    assert evidence["api_errors"] == []


def test_draft_selection_refuses_ambiguity():
    rows = [
        {"artifact_id": "draft-1", "metadata": {"name": "Orders EU"}},
        {"artifact_id": "draft-2", "metadata": {"name": "Orders US"}},
    ]
    with pytest.raises(SelectionError):
        select_draft(rows, "Orders", None)
