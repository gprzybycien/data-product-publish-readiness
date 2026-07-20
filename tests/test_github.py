from pathlib import Path
from types import SimpleNamespace

import pytest

from dpp_readiness.github import ApprovalError, create_issue


def test_issue_creation_requires_exact_approval(tmp_path: Path):
    body = tmp_path / "issue.md"
    body.write_text("preview", encoding="utf-8")
    with pytest.raises(ApprovalError):
        create_issue(
            repo="owner/repo",
            title="title",
            body_file=body,
            approval="yes",
        )


def test_issue_creation_uses_argument_list_without_shell(tmp_path: Path):
    body = tmp_path / "issue.md"
    body.write_text("preview", encoding="utf-8")
    captured = {}

    def runner(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return SimpleNamespace(stdout="https://github.com/owner/repo/issues/1\n")

    url = create_issue(
        repo="owner/repo",
        title="title",
        body_file=body,
        approval="APPROVE ISSUE",
        runner=runner,
    )
    assert url.endswith("/issues/1")
    assert captured["argv"][:3] == ["gh", "issue", "create"]
    assert "shell" not in captured["kwargs"]
