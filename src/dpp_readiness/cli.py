"""Command-line interface used directly or through OpenClaw."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dpp_readiness.assessor import assess_evidence, load_taxonomy
from dpp_readiness.client import ConfigurationError, WDIClient, WDIError
from dpp_readiness.collector import collect_evidence
from dpp_readiness.github import ApprovalError, create_issue
from dpp_readiness.reporting import propose_patch, render_issue, render_report


def _client() -> WDIClient:
    return WDIClient(
        api_key=os.getenv("WDI_API_KEY", ""),
        base_url=os.getenv("WDI_BASE_URL", "https://api.dataplatform.cloud.ibm.com"),
    )


def _read_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-") or "product"


def _run_directory(base: str | Path, name: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = Path(base).expanduser().resolve() / f"{stamp}-{_slug(name)}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dpp-readiness",
        description="Assess IBM Data Product Hub drafts without modifying IBM resources.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "auth-test", help="Validate IBM IAM authentication without printing a token"
    )
    subparsers.add_parser("catalog-id", help="Print the default Data Product Hub catalog ID")

    search = subparsers.add_parser("search-drafts", help="Search draft data products")
    search.add_argument("--query", default="*")

    run = subparsers.add_parser("run", help="Collect evidence and generate all v1.0 outputs")
    selector = run.add_mutually_exclusive_group(required=True)
    selector.add_argument("--name")
    selector.add_argument("--version-id")
    run.add_argument("--consumer", required=True)
    run.add_argument("--task", required=True)
    run.add_argument("--criticality", default="not supplied")
    run.add_argument("--taxonomy")
    run.add_argument("--output-base", default="artifacts")

    assess = subparsers.add_parser("assess", help="Assess a previously collected evidence file")
    assess.add_argument("--evidence", required=True)
    assess.add_argument("--context", required=True)
    assess.add_argument("--taxonomy")
    assess.add_argument("--output", required=True)

    issue = subparsers.add_parser("create-issue", help="Create a previously previewed GitHub issue")
    issue.add_argument("--report", required=True)
    issue.add_argument("--body-file", required=True)
    issue.add_argument("--repo", default=os.getenv("GITHUB_REPO"))
    issue.add_argument("--approval", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "auth-test":
            print(json.dumps(_client().auth_test(), indent=2))
            return 0
        if args.command == "catalog-id":
            print(_client().get_default_hub_catalog_id())
            return 0
        if args.command == "search-drafts":
            rows = _client().search_drafts(args.query)
            summary = [
                {
                    "name": row.get("metadata", {}).get("name"),
                    "version_id": row.get("artifact_id"),
                    "state": row.get("entity", {}).get("data_product_version", {}).get("state"),
                }
                for row in rows
            ]
            print(json.dumps(summary, indent=2))
            return 0
        if args.command == "run":
            evidence = collect_evidence(_client(), name=args.name, version_id=args.version_id)
            product_name = (
                evidence.get("draft", {}).get("metadata", {}).get("name")
                or args.name
                or args.version_id
                or "product"
            )
            context = {
                "consumer": args.consumer,
                "task": args.task,
                "criticality": args.criticality,
            }
            report = assess_evidence(evidence, context, load_taxonomy(args.taxonomy))
            run_dir = _run_directory(args.output_base, product_name)
            evidence_path = run_dir / "evidence.json"
            report_json_path = run_dir / "readiness-report.json"
            report_md_path = run_dir / "readiness-report.md"
            issue_path = run_dir / "github-issue-preview.md"
            patch_path = run_dir / "proposed-draft-update.json"
            _write_json(evidence_path, evidence)
            _write_json(report_json_path, report)
            report_md_path.write_text(render_report(report), encoding="utf-8")
            _, issue_body = render_issue(report)
            issue_path.write_text(issue_body, encoding="utf-8")
            _write_json(patch_path, propose_patch(report))
            print(
                json.dumps(
                    {
                        "decision": report["decision"],
                        "run_directory": str(run_dir),
                        "evidence": str(evidence_path),
                        "report": str(report_json_path),
                        "issue_preview": str(issue_path),
                        "proposed_patch": str(patch_path),
                    },
                    indent=2,
                )
            )
            return 0
        if args.command == "assess":
            report = assess_evidence(
                _read_json(args.evidence),
                _read_json(args.context),
                load_taxonomy(args.taxonomy),
            )
            output = Path(args.output).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            _write_json(output, report)
            print(output)
            return 0
        if args.command == "create-issue":
            if not args.repo:
                raise ConfigurationError("--repo or GITHUB_REPO is required")
            report = _read_json(args.report)
            title, expected_body = render_issue(report)
            body_file = Path(args.body_file).expanduser().resolve()
            if body_file.read_text(encoding="utf-8") != expected_body:
                raise ApprovalError("Issue preview does not match the supplied report")
            print(
                create_issue(
                    repo=args.repo,
                    title=title,
                    body_file=body_file,
                    approval=args.approval,
                )
            )
            return 0
    except (WDIError, ApprovalError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=__import__("sys").stderr)
        return 2
    return 1
