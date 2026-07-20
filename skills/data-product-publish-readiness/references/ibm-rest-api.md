# IBM REST evidence reference

## Contents

1. Authentication
2. Data Product Hub catalog
3. Draft search
4. Draft and contract
5. Assets and glossary semantics
6. Safety restrictions

## Authentication

Exchange `WDI_API_KEY` for an in-memory IAM bearer token at:

```text
POST https://iam.cloud.ibm.com/identity/token
```

Never record the key or token in an artifact or issue.

## Data Product Hub catalog

```text
GET /v2/catalogs/ibm-default-hub
```

Use `metadata.guid` as the Data Product Hub catalog ID.

## Draft search

```text
POST /v3/search?role=viewer&auth_scope=ibm_data_product_catalog&tenant_scope=true
```

Require:

- `metadata.artifact_type = ibm_data_product_version`
- `entity.data_product_version.state = draft`
- `entity.assets.catalog_id = <default hub catalog ID>`

Treat `artifact_id` as the data-product version ID.

## Draft and contract

```text
GET /data_product_exchange/v1/data_products/-/drafts/{version_id}@{catalog_id}
```

Read the contract-term ID from the draft, then request:

```text
GET /data_product_exchange/v1/data_products/-/drafts/{qualified_id}/contract_terms/{contract_id}/format?format=odcs&format_version=3
```

## Assets and glossary semantics

```text
GET /v2/assets/{asset_id}?catalog_id={catalog_id}
POST /v3/search
```

Read attached semantics from:

- `metadata.term_global_ids`
- `metadata.terms`
- `metadata.classification_global_ids`
- `metadata.classifications`

Use IDs as canonical. Mark a lookup ambiguous when an exact-name expansion does not resolve to exactly one artifact.

## Safety restrictions

Only IBM `GET` and the read-only `/v3/search` POST are allowed. Block all IBM `PUT`, `PATCH`, `DELETE`, publication, creation, and workflow actions in v1.0.
