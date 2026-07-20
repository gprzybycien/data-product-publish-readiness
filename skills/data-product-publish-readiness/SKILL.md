---
name: data-product-publish-readiness
description: Assess an IBM Data Product Hub draft before marketplace publication using REST evidence, IBM glossary semantics, controlled readiness rules, and approval-gated GitHub issues.
---

# Data Product Publish Readiness

Use the installed `dpp-readiness` CLI. Default to `ASSESS_ONLY` behavior.

## Collect required context

Require:

- one draft name or version ID;
- intended consumer;
- intended business task;
- criticality;
- GitHub repository only when an issue is requested.

If multiple drafts match, present the candidates and stop. Never select silently.

## Assess

Run:

```bash
dpp-readiness run \
  --name "<draft name>" \
  --consumer "<consumer>" \
  --task "<business task>" \
  --criticality "<criticality>" \
  --output-base artifacts
```

Read `evidence.json`, `readiness-report.json`, and `github-issue-preview.md` from the returned run directory.

Separate:

1. observed API evidence;
2. deterministic rule findings;
3. inferences requiring owner confirmation;
4. missing evidence.

Always include the generated `Business Glossary checks` section when presenting or
creating a GitHub issue. It must identify the assets checked, every assigned business
term and classification by name and ID, and whether the assignment resolved uniquely.
Preserve the scope note: canonical resolution does not prove approval, semantic fitness,
or compliance with an enterprise policy.

Use only `READY`, `READY_WITH_CONDITIONS`, `BLOCKED`, or `INSUFFICIENT_EVIDENCE`.
Do not invent business definitions, owners, policy requirements, glossary assignments, or API evidence.

## Create a GitHub issue

Show the repository, title, and complete issue preview. Require the user's exact literal response:

```text
APPROVE ISSUE
```

Only then run:

```bash
dpp-readiness create-issue \
  --report "<run-dir>/readiness-report.json" \
  --body-file "<run-dir>/github-issue-preview.md" \
  --repo "<owner/repository>" \
  --approval "APPROVE ISSUE"
```

## Safety boundary

- Do not call IBM `PUT`, `PATCH`, or `DELETE` endpoints.
- Do not publish, update, or delete a data product.
- Do not create or update governance artifacts.
- Treat `proposed-draft-update.json` as a non-executable owner-review artifact.
- Do not expose API keys, bearer tokens, cookies, or authorization headers.
- Do not create or change a GitHub issue without explicit approval.

For verified endpoint details and evidence fields, read [references/ibm-rest-api.md](references/ibm-rest-api.md).
