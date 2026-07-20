"""Read-only REST client for IBM watsonx.data intelligence SaaS APIs."""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import urlsplit

import requests


class WDIError(RuntimeError):
    """Base error for REST integration failures."""


class ConfigurationError(WDIError):
    """Raised when required configuration is absent or invalid."""


class ApiError(WDIError):
    """Raised for a non-successful IBM API response without exposing its body."""

    def __init__(self, status_code: int, path: str, request_id: str | None = None):
        suffix = f"; request_id={request_id}" if request_id else ""
        super().__init__(f"IBM API returned HTTP {status_code} for {path}{suffix}")
        self.status_code = status_code
        self.path = path
        self.request_id = request_id


class ReadOnlyViolation(WDIError):
    """Raised when code attempts an operation outside the read-only allowlist."""


class ContractNotAttached(WDIError):
    """Raised when the draft contains no contract reference."""


class WDIClient:
    """Small REST adapter with an intentionally restrictive operation allowlist."""

    IAM_URL = "https://iam.cloud.ibm.com/identity/token"
    ALLOWED_POST_PATHS = frozenset({"/v3/search"})

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.dataplatform.cloud.ibm.com",
        *,
        timeout: float = 30.0,
        session: requests.Session | None = None,
    ) -> None:
        if not api_key or api_key.startswith("replace-"):
            raise ConfigurationError("WDI_API_KEY is required")
        parsed = urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ConfigurationError("WDI_BASE_URL must be an HTTPS URL")
        hostname = (parsed.hostname or "").casefold()
        if hostname != "dataplatform.cloud.ibm.com" and not hostname.endswith(
            ".dataplatform.cloud.ibm.com"
        ):
            raise ConfigurationError("v1.0 SaaS mode requires a dataplatform.cloud.ibm.com host")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self._access_token: str | None = None
        self._token_expires_at = 0.0

    def _get_access_token(self) -> str:
        if self._access_token and time.time() < self._token_expires_at - 60:
            return self._access_token
        response = self.session.post(
            self.IAM_URL,
            data={
                "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                "apikey": self.api_key,
            },
            headers={"Accept": "application/json"},
            auth=("bx", "bx"),
            timeout=self.timeout,
        )
        if not 200 <= response.status_code < 300:
            raise ApiError(response.status_code, "/identity/token")
        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise WDIError("IBM IAM response did not contain an access token")
        expires_in = int(payload.get("expires_in", 3600))
        self._access_token = token
        self._token_expires_at = time.time() + expires_in
        return token

    def auth_test(self) -> dict[str, Any]:
        self._get_access_token()
        return {
            "authentication": "SUCCESS",
            "expires_in_seconds": max(0, int(self._token_expires_at - time.time())),
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        method = method.upper()
        normalized_path = "/" + path.lstrip("/")
        if method != "GET" and not (
            method == "POST" and normalized_path in self.ALLOWED_POST_PATHS
        ):
            raise ReadOnlyViolation(f"Blocked non-read operation: {method} {normalized_path}")

        response = self.session.request(
            method,
            f"{self.base_url}{normalized_path}",
            headers={
                "Authorization": f"Bearer {self._get_access_token()}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            params=params,
            json=json,
            timeout=self.timeout,
        )
        if not 200 <= response.status_code < 300:
            request_id = response.headers.get("X-Global-Transaction-ID")
            raise ApiError(response.status_code, normalized_path, request_id)
        if not response.content:
            return {}
        payload = response.json()
        if not isinstance(payload, dict):
            raise WDIError(f"Expected JSON object from {normalized_path}")
        return payload

    def get_default_hub_catalog(self) -> dict[str, Any]:
        return self._request("GET", "/v2/catalogs/ibm-default-hub")

    def get_default_hub_catalog_id(self) -> str:
        payload = self.get_default_hub_catalog()
        catalog_id = payload.get("metadata", {}).get("guid")
        if not catalog_id:
            raise WDIError(
                "Default Data Product Hub catalog response did not contain metadata.guid"
            )
        return str(catalog_id)

    def search_drafts(self, query: str = "*", catalog_id: str | None = None) -> list[dict]:
        catalog_id = catalog_id or self.get_default_hub_catalog_id()
        query = query.strip() or "*"
        should = [
            {
                "gs_user_query": {
                    "search_string": query,
                    "search_fields": ["metadata.name", "metadata.description", "metadata.tags"],
                    "semantic_search_enabled": True,
                    "nlq_analyzer_enabled": True,
                    "keyword_search_enabled": True,
                }
            }
        ]
        payload = {
            "_source": [
                "artifact_id",
                "last_updated_at",
                "metadata.name",
                "metadata.description",
                "metadata.tags",
                "metadata.created_on",
                "entity.assets.catalog_id",
                "entity.data_product_version",
                "custom_attributes",
            ],
            "query": {
                "bool": {
                    "should": should,
                    "minimum_should_match": 1,
                    "filter": [
                        {"terms": {"metadata.artifact_type": ["ibm_data_product_version"]}},
                        {"terms": {"entity.data_product_version.state": ["draft"]}},
                        {"terms": {"entity.assets.catalog_id": [catalog_id]}},
                    ],
                }
            },
            "size": 50,
        }
        response = self._request(
            "POST",
            "/v3/search",
            params={
                "role": "viewer",
                "auth_scope": "ibm_data_product_catalog",
                "tenant_scope": "true",
            },
            json=payload,
        )
        return list(response.get("rows", []))

    @staticmethod
    def qualified_version_id(version_id: str, catalog_id: str) -> str:
        WDIClient._validate_identifier(version_id, "version_id", allow_at=True)
        WDIClient._validate_identifier(catalog_id, "catalog_id")
        return version_id if "@" in version_id else f"{version_id}@{catalog_id}"

    @staticmethod
    def _validate_identifier(value: str, field: str, *, allow_at: bool = False) -> None:
        pattern = r"[A-Za-z0-9_.:@-]+" if allow_at else r"[A-Za-z0-9_.:-]+"
        if not value or not re.fullmatch(pattern, value):
            raise ConfigurationError(f"Invalid {field}")

    def get_draft(self, version_id: str, catalog_id: str) -> dict[str, Any]:
        qualified = self.qualified_version_id(version_id, catalog_id)
        return self._request("GET", f"/data_product_exchange/v1/data_products/-/drafts/{qualified}")

    @staticmethod
    def extract_contract_terms_id(value: Any) -> str | None:
        if isinstance(value, dict):
            terms = value.get("contract_terms")
            if isinstance(terms, list):
                for item in terms:
                    if isinstance(item, dict) and item.get("id"):
                        return str(item["id"])
            for child in value.values():
                found = WDIClient.extract_contract_terms_id(child)
                if found:
                    return found
        elif isinstance(value, list):
            for child in value:
                found = WDIClient.extract_contract_terms_id(child)
                if found:
                    return found
        return None

    def get_draft_contract(
        self, version_id: str, catalog_id: str, draft: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        qualified = self.qualified_version_id(version_id, catalog_id)
        draft = draft or self.get_draft(version_id, catalog_id)
        contract_terms_id = self.extract_contract_terms_id(draft)
        if not contract_terms_id:
            raise ContractNotAttached("Draft does not reference contract terms")
        self._validate_identifier(contract_terms_id, "contract_terms_id")
        return self._request(
            "GET",
            "/data_product_exchange/v1/data_products/-/drafts/"
            f"{qualified}/contract_terms/{contract_terms_id}/format",
            params={"format": "odcs", "format_version": "3"},
        )

    def get_asset(self, asset_id: str, catalog_id: str) -> dict[str, Any]:
        self._validate_identifier(asset_id, "asset_id")
        self._validate_identifier(catalog_id, "catalog_id")
        return self._request("GET", f"/v2/assets/{asset_id}", params={"catalog_id": catalog_id})

    def get_asset_semantics(self, asset_id: str, catalog_id: str) -> dict[str, Any]:
        self._validate_identifier(asset_id, "asset_id")
        self._validate_identifier(catalog_id, "catalog_id")
        payload = {
            "query": {
                "bool": {
                    "must": [
                        {"match": {"artifact_id": asset_id}},
                        {"match": {"entity.assets.catalog_id": catalog_id}},
                    ]
                }
            }
        }
        response = self._request(
            "POST",
            "/v3/search",
            params={
                "role": "viewer",
                "auth_cache": "true",
                "auth_scope": "catalog",
                "tenant_scope": "true",
            },
            json=payload,
        )
        rows = response.get("rows", [])
        metadata = rows[0].get("metadata", {}) if rows else {}
        return {
            "terms": [
                {"id": term_id, "name": term_name, "type": "business_term"}
                for term_id, term_name in zip(
                    metadata.get("term_global_ids", []), metadata.get("terms", []), strict=False
                )
            ],
            "classifications": [
                {"id": class_id, "name": class_name, "type": "classification"}
                for class_id, class_name in zip(
                    metadata.get("classification_global_ids", []),
                    metadata.get("classifications", []),
                    strict=False,
                )
            ],
        }

    @staticmethod
    def _artifact_identity(row: dict[str, Any]) -> str | None:
        candidates = [
            row.get("artifact_id"),
            row.get("metadata", {}).get("global_id"),
            row.get("entity", {}).get("artifacts", {}).get("global_id"),
            row.get("entity", {}).get("artifacts", {}).get("artifact_id"),
        ]
        return next((str(value) for value in candidates if value), None)

    def explain_governance_artifact(
        self, name: str, artifact_id: str | None = None
    ) -> dict[str, Any]:
        payload = {
            "query": {"bool": {"must": [{"match": {"metadata.name": {"query": name}}}]}},
            "size": 20,
        }
        response = self._request(
            "POST",
            "/v3/search",
            params={"auth_cache": "true", "tenant_scope": "true"},
            json=payload,
        )
        rows = response.get("rows", [])
        exact = [row for row in rows if row.get("metadata", {}).get("name") == name]
        if artifact_id:
            canonical = [
                row
                for row in exact
                if (self._artifact_identity(row) or "").split("@")[0] == artifact_id.split("@")[0]
            ]
            if canonical:
                exact = canonical
        identities = {self._artifact_identity(row) for row in exact}
        identities.discard(None)
        return {
            "name": name,
            "matches": exact,
            "ambiguous": not exact or len(identities) > 1,
        }
