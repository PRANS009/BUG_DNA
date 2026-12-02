"""Git-object review CLI tests: no project source is checked out or executed."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.review_engine import GitRevisionError, review_repository


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def review_repo(tmp_path):
    repo = tmp_path / "agency-orders"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.email", "fixture@example.test")
    git(repo, "config", "user.name", "BugDNA fixture")
    (repo / "orders.py").write_text(
        "def normalize_items(items=[]):\n    return items\n\n"
        "def lookup(order_id):\n    try:\n        return order_id\n    except:\n        return None\n",
        encoding="utf-8",
    )
    base_sha = commit(repo, "base order processor")
    git(repo, "checkout", "-b", "feature/discount")
    (repo / "orders.py").write_text(
        "# Discount handling\n# Added in this PR\n\n"
        "def normalize_items(items=[]):\n    return items\n\n"
        "def lookup(order_id):\n    try:\n        return order_id\n    except:\n        return None\n\n"
        "def apply_discount(order, discounts=[]):\n    return order\n",
        encoding="utf-8",
    )
    pr_sha = commit(repo, "add discount support")
    git(repo, "checkout", "main")
    (repo / "target_only.py").write_text("eval('should not be in the PR report')\n")
    target_sha = commit(repo, "unrelated target-branch change")
    git(repo, "checkout", "feature/discount")
    (repo / "orders.py").write_text(
        "# Discount handling\n# Added in this PR\n\n"
        "def normalize_items(items=[]):\n    return items\n\n"
        "def lookup(order_id):\n    try:\n        return order_id\n    except:\n        return None\n\n"
        "def apply_discount(order, discounts=None):\n"
        "    if discounts is None:\n        discounts = []\n"
        "    return order\n",
        encoding="utf-8",
    )
    fixed_sha = commit(repo, "fix mutable default")
    git(repo, "checkout", "-b", "incomplete-review", pr_sha)
    (repo / "orders.py").write_text("def normalize_items(items=:\n    return items\n")
    incomplete_sha = commit(repo, "introduce parse failure")
    git(repo, "checkout", "feature/discount")
    return repo, base_sha, target_sha, pr_sha, fixed_sha, incomplete_sha


def test_base_review_uses_merge_base_and_preserves_line_movement(review_repo):
    repo, base_sha, target_sha, pr_sha, _, _ = review_repo
    report = review_repository(repo, "main", pr_sha, config_path=None)
    assert report.base.sha == base_sha
    assert report.target.sha == target_sha
    assert report.head.sha == pr_sha
    assert report.summary.new == 1
    assert report.summary.pre_existing >= 2
    assert report.summary.needs_review == 0
    assert "target_only.py" not in {finding.path for finding in report.findings}
    moved = next(
        item
        for item in report.findings
        if item.rule_id == "BD101" and item.state == "pre_existing"
    )
    assert moved.baseline and moved.current
    assert moved.baseline.line != moved.current.line
    introduced = next(item for item in report.findings if item.state == "new")
    assert introduced.rule_id == "BD101"
    assert introduced.symbol == "apply_discount"


def test_follow_up_reports_only_fixes_since_previous_pr_head(review_repo):
    repo, _, _, pr_sha, fixed_sha, _ = review_repo
    report = review_repository(
        repo, "main", fixed_sha, previous_head_ref=pr_sha, config_path=None
    )
    assert report.summary.new == 0
    assert report.summary.fixed_since_previous_review == 1
    assert report.fixed_since_previous_review is not None
    fixed = report.fixed_since_previous_review.findings
    assert len(fixed) == 1
    assert fixed[0].rule_id == "BD101"
    assert fixed[0].symbol == "apply_discount"
    assert fixed[0].state == "fixed_since_previous_review"


def test_renamed_file_matches_findings_by_exact_context(review_repo):
    repo, base_sha, _, _, _, _ = review_repo
    git(repo, "checkout", "-b", "rename-review", base_sha)
    git(repo, "mv", "orders.py", "renamed_orders.py")
    renamed_sha = commit(repo, "rename order module")

    report = review_repository(repo, "main", renamed_sha, config_path=None)
    assert [(item.previous_path, item.current_path) for item in report.renames] == [
        ("orders.py", "renamed_orders.py")
    ]
    moved = [
        item
        for item in report.findings
        if item.baseline and item.baseline.path == "orders.py"
    ]
    assert len(moved) == 2
    assert all(item.state == "pre_existing" for item in moved)
    assert all(item.current and item.current.path == "renamed_orders.py" for item in moved)


def test_non_python_only_change_has_distinct_status(review_repo):
    repo, base_sha, _, _, _, _ = review_repo
    git(repo, "checkout", "-b", "docs-only-review", base_sha)
    (repo / "README.md").write_text("Documentation only.\n", encoding="utf-8")
    head_sha = commit(repo, "document the order service")

    report = review_repository(repo, "main", head_sha, config_path=None)
    assert report.status == "no_applicable_files"
    assert report.changed_files == ["README.md"]
    assert any("No Python source files changed" in item for item in report.diagnostics)


def test_parse_failure_remains_needs_review_and_is_listed(review_repo):
    repo, _, _, _, _, incomplete_sha = review_repo
    report = review_repository(repo, "main", incomplete_sha, config_path=None)
    assert report.status == "partial"
    assert report.coverage["head"].failed_files == 1
    assert report.coverage["head"].errors[0]["path"] == "orders.py"
    assert report.summary.needs_review >= 2
    assert not any(item.state == "fixed_by_pr" for item in report.findings)
    legacy = [
        item
        for item in report.findings
        if item.state == "needs_review" and item.path == "orders.py"
    ]
    assert legacy
    assert all("could not provide rule coverage" in item.explanation for item in legacy)


def test_identical_findings_are_not_matched_many_to_one(review_repo):
    repo, _, _, _, _, _ = review_repo
    git(repo, "checkout", "main")
    (repo / "duplicates.py").write_text(
        "def duplicate_defaults(first=[], second=[]):\n    return first, second\n",
        encoding="utf-8",
    )
    duplicate_base = commit(repo, "add indistinguishable duplicate findings")
    git(repo, "checkout", "-b", "duplicate-review")
    (repo / "duplicates.py").write_text(
        "# Move the same two observations without changing their syntax.\n"
        "def duplicate_defaults(first=[], second=[]):\n    return first, second\n",
        encoding="utf-8",
    )
    duplicate_head = commit(repo, "rescan duplicate findings")

    report = review_repository(
        repo, duplicate_base, duplicate_head, config_path=None
    )
    repeated = [item for item in report.findings if item.path == "duplicates.py"]
    assert len(repeated) == 4
    assert all(item.state == "needs_review" for item in repeated)
    assert all(item.baseline is None or item.current is None for item in repeated)


def test_dirty_worktree_is_never_modified_and_json_is_deterministic(review_repo):
    repo, _, _, pr_sha, _, _ = review_repo
    source = repo / "orders.py"
    source.write_text(source.read_text() + "\n# uncommitted local note\n")
    (repo / "untracked.py").write_text("marker = 'outside all commits'\n")
    before_source = source.read_bytes()
    before_status = git(repo, "status", "--porcelain")
    first = review_repository(repo, "main", pr_sha, config_path=None)
    second = review_repository(repo, "main", pr_sha, config_path=None)
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert source.read_bytes() == before_source
    assert git(repo, "status", "--porcelain") == before_status
    assert "untracked.py" not in {finding.path for finding in first.findings}


def test_cli_json_output_and_missing_revision(review_repo):
    repo, _, _, pr_sha, _, _ = review_repo
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(backend)}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.cli",
            "review",
            "--repo",
            str(repo),
            "--base",
            "main",
            "--head",
            pr_sha,
            "--no-config",
            "--format",
            "json",
        ],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["schema_version"] == "bugdna.pr-review.v1"
    assert payload["summary"]["new"] == 1
    missing = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.cli",
            "review",
            "--repo",
            str(repo),
            "--base",
            "does-not-exist",
            "--head",
            pr_sha,
        ],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode == 2
    assert "revision is unavailable" in missing.stderr


def test_previous_head_must_be_ancestor(review_repo):
    repo, _, target_sha, pr_sha, _, _ = review_repo
    with pytest.raises(GitRevisionError, match="ancestor"):
        review_repository(
            repo, "main", pr_sha, previous_head_ref=target_sha, config_path=None
        )


def test_pr_cannot_disable_a_rule_to_claim_an_old_finding_fixed(review_repo):
    repo, base_sha, _, _, _, _ = review_repo
    git(repo, "checkout", "-b", "policy-base", base_sha)
    (repo / ".bugdna.toml").write_text(
        "[tool.bugdna]\ndisabled_rules = []\n", encoding="utf-8"
    )
    trusted_policy = commit(repo, "set trusted target policy")
    git(repo, "checkout", "-b", "policy-pr")
    (repo / ".bugdna.toml").write_text(
        '[tool.bugdna]\ndisabled_rules = ["BD103"]\n', encoding="utf-8"
    )
    pr_head = commit(repo, "disable bare-except rule in proposed policy")

    report = review_repository(
        repo, "policy-base", pr_head, config_path=".bugdna.toml"
    )
    assert report.base.sha == trusted_policy
    assert any(item.rule_id == "BD103" and item.state == "pre_existing" for item in report.findings)
    assert any("changed in this PR" in item for item in report.diagnostics)


def test_invalid_target_policy_is_rejected(review_repo):
    repo, base_sha, _, _, _, _ = review_repo
    git(repo, "checkout", "-b", "invalid-policy-base", base_sha)
    (repo / ".bugdna.toml").write_text(
        "[tool.bugdna\ndisabled_rules = [\"BD103\"]\n", encoding="utf-8"
    )
    policy_sha = commit(repo, "introduce invalid policy")
    git(repo, "checkout", "-b", "invalid-policy-head")
    (repo / "safe.py").write_text("value = 1\n", encoding="utf-8")
    head_sha = commit(repo, "make a code change")

    with pytest.raises(ValueError, match="Invalid BugDNA config"):
        review_repository(
            repo, policy_sha, head_sha, config_path=".bugdna.toml"
        )
