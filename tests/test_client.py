import pytest

from dpp_readiness.client import ConfigurationError, ReadOnlyViolation, WDIClient


class FakeResponse:
    status_code = 200
    headers = {}
    content = b"{}"

    def __init__(self, payload):
        self.payload = payload
        self.content = b"x"

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self):
        self.requests = []

    def post(self, url, **kwargs):
        if url.endswith("/identity/token"):
            return FakeResponse({"access_token": "secret-token", "expires_in": 3600})
        raise AssertionError(url)

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        if url.endswith("/v2/catalogs/ibm-default-hub"):
            return FakeResponse({"metadata": {"guid": "catalog-123"}})
        if url.endswith("/v3/search"):
            return FakeResponse({"rows": []})
        return FakeResponse({})


def test_client_blocks_write_methods_before_network_call():
    session = FakeSession()
    client = WDIClient("test-key", session=session)
    with pytest.raises(ReadOnlyViolation):
        client._request("PATCH", "/data_product_exchange/v1/data_products/x", json={})
    assert session.requests == []


def test_client_rejects_non_ibm_saas_host():
    with pytest.raises(ConfigurationError):
        WDIClient("test-key", base_url="https://example.com")


def test_search_uses_draft_and_catalog_filters():
    session = FakeSession()
    client = WDIClient("test-key", session=session)
    client.search_drafts("Orders")
    method, url, kwargs = session.requests[-1]
    filters = kwargs["json"]["query"]["bool"]["filter"]
    assert method == "POST"
    assert url.endswith("/v3/search")
    assert {"terms": {"entity.data_product_version.state": ["draft"]}} in filters
    assert {"terms": {"entity.assets.catalog_id": ["catalog-123"]}} in filters
