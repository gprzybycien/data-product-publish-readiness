"""Approval-gated GitHub issue creation through the GitHub CLI."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


class ApprovalError(RuntimeError):
    """Raised when the required human approval phrase is absent."""


def create_issue(
    *,
    repo: str,
    title: str,
    body_file: str | Path,
    approval: str,
    runner=subprocess.run,
) -> str:
    if approval != "APPROVE ISSUE":
        raise ApprovalError("Exact approval phrase APPROVE ISSUE is required")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Repository must use owner/name form")
    body_path = Path(body_file).expanduser().resolve()
    if not body_path.is_file():
        raise FileNotFoundError(body_path)
    completed = runner(
        [
            "gh",
            "issue",
            "create",
            "--repo",
            repo,
            "--title",
            title,
            "--body-file",
            str(body_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()
