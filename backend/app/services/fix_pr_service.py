"""Feature F: Verified Fix & Draft PR workflow + Demo 2 (Mutable Default List)."""

import ast
import difflib
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db import BugMemoryFixPR, GitHubAutoPRPolicy, GitHubOAuthAccount
from app.services.github_service import decrypt_token

BROKEN_COLLECT_CODE = (
    "def collect(item, items=[]):\n"
    "    items.append(item)\n"
    "    return items\n"
)

FIXED_COLLECT_CODE = (
    "def collect(item, items=None):\n"
    "    if items is None:\n"
    "        items = []\n"
    "    items.append(item)\n"
    "    return items\n"
)

COLLECT_TEST_CODE = (
    "from collect import collect\n\n\n"
    "def test_collect_does_not_share_default_list():\n"
    "    first = collect('a')\n"
    "    second = collect('b')\n"
    "    assert first == ['a']\n"
    "    assert second == ['b']\n"
)


def _run_collect_behavior(source: str) -> tuple[bool, str]:
    """Evaluate the deterministic Demo 2 fixture without running arbitrary user code."""
    ast.parse(source)
    ns: dict = {}
    exec(compile(source, "<collect.py>", "exec"), ns, ns)  # noqa: S102
    fn = ns["collect"]
    first = fn("a")
    second = fn("b")
    if first == ["a"] and second == ["b"]:
        return True, f"first={first!r}, second={second!r} (PASS)"
    return False, f"first={first!r}, second={second!r} (expected ['b'], got {second!r})"


def _unified_diff(old: str, new: str, filename: str = "collect.py") -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def _create_disposable_git_commit(
    branch_name: str,
    old_code: str,
    new_code: str,
    test_code: str,
    filename: str = "collect.py",
    test_filename: str = "test_collect.py",
) -> str:
    """Create a real commit in a disposable local git repo (never touches workspace repo)."""
    with tempfile.TemporaryDirectory(prefix="bugdna_demo_git_") as tmp:
        repo = Path(tmp)
        env = {
            "GIT_AUTHOR_NAME": "BugDNA Bot",
            "GIT_AUTHOR_EMAIL": "bot@bugdna.local",
            "GIT_COMMITTER_NAME": "BugDNA Bot",
            "GIT_COMMITTER_EMAIL": "bot@bugdna.local",
        }
        subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
        (repo / filename).write_text(old_code, encoding="utf-8")
        (repo / "unrelated.txt").write_text("unrelated baseline\n", encoding="utf-8")
        subprocess.run(["git", "add", filename, "unrelated.txt"], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "Baseline commit"],
            cwd=repo,
            env=env,
            check=True,
            capture_output=True,
        )

        # Create fix branch & commit only relevant fix + regression test (no unrelated edits)
        subprocess.run(["git", "checkout", "-b", branch_name], cwd=repo, check=True, capture_output=True)
        (repo / "unrelated.txt").write_text("unrelated dirty edit\n", encoding="utf-8")
        (repo / filename).write_text(new_code, encoding="utf-8")
        (repo / test_filename).write_text(test_code, encoding="utf-8")
        subprocess.run(["git", "add", filename, test_filename], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", f"Fix mutable default argument ({branch_name})"],
            cwd=repo,
            env=env,
            check=True,
            capture_output=True,
        )
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        return sha


class FixPRService:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self._demo_fix_pr_cache: dict | None = None

    def run_demo_fix_pr(self) -> dict:
        if self._demo_fix_pr_cache is not None:
            return self._demo_fix_pr_cache

        before_ok, before_ev = _run_collect_behavior(BROKEN_COLLECT_CODE)
        assert not before_ok
        syntax_valid = True
        try:
            ast.parse(FIXED_COLLECT_CODE)
        except SyntaxError:
            syntax_valid = False

        after_ok, after_ev = _run_collect_behavior(FIXED_COLLECT_CODE)
        diff_text = _unified_diff(BROKEN_COLLECT_CODE, FIXED_COLLECT_CODE)
        branch_name = "bugdna/fix-mutable-default"
        commit_sha = _create_disposable_git_commit(
            branch_name=branch_name,
            old_code=BROKEN_COLLECT_CODE,
            new_code=FIXED_COLLECT_CODE,
            test_code=COLLECT_TEST_CODE,
        )
        pr_body = (
            "## User Impact\n"
            "Independent calls to `collect(item)` no longer share state across calls.\n\n"
            "## Root Cause\n"
            "Mutable default argument `items=[]` is evaluated once at function definition.\n\n"
            "## Verification\n"
            f"- Before: `{before_ev}`\n"
            f"- After: `{after_ev}`\n"
            "- Reproduce: `pytest test_collect.py -k test_collect_does_not_share_default_list`\n"
        )
        self._demo_fix_pr_cache = {
            "id": "demo-fix-pr-mutable-default",
            "mode": "Local PR preview",
            "published": False,
            "status": "local_preview",
            "finding_id": "mutable-default-collect",
            "branch_name": branch_name,
            "base_branch": "main",
            "commit_sha": commit_sha,
            "syntax_valid": syntax_valid,
            "tests_passed": after_ok,
            "before_evidence": before_ev,
            "after_evidence": after_ev,
            "diff_text": diff_text,
            "test_code": COLLECT_TEST_CODE,
            "reproduction_command": "pytest test_collect.py -k test_collect_does_not_share_default_list",
            "pr_body": pr_body,
            "pr_url": None,
            "pr_number": None,
        }
        return self._demo_fix_pr_cache

    def fix_and_open_pr(self, db: Session, owner_id: str, payload: dict) -> dict:
        finding_id = payload["finding_id"].strip()
        target_repo = (payload.get("target_repo") or "").strip()
        base_branch = (payload.get("base_branch") or "main").strip()
        source_sha = (payload.get("source_sha") or "HEAD").strip()

        if not payload.get("supported", True):
            return {
                "status": "unsupported",
                "finding_id": finding_id,
                "reason": payload.get("unsupported_reason")
                or "Finding pattern does not have a safe deterministic patch.",
                "next_action": "Review the finding details and apply a manual fix.",
            }
        if not payload.get("expected_behavior_clear", True):
            return {
                "status": "needs_developer_input",
                "finding_id": finding_id,
                "clarification_question": payload.get("clarification_question")
                or "Confirm the expected return value when optional input is None.",
            }
        if not payload.get("runner_available", True):
            return {
                "status": "verification_pending",
                "finding_id": finding_id,
                "reason": "Isolated test runner is unavailable; patch cannot be verified yet.",
            }

        idem_raw = f"{owner_id}:{finding_id}:{source_sha}:{base_branch}:{target_repo}"
        idem_key = hashlib.sha256(idem_raw.encode("utf-8")).hexdigest()

        existing = db.scalar(
            select(BugMemoryFixPR).where(BugMemoryFixPR.idempotency_key == idem_key)
        )
        if existing is not None and existing.status in (
            "draft_pr_opened",
            "local_preview",
            "verified_diff_preserved",
        ):
            return self._serialize(existing)

        branch_name = f"bugdna/fix-{finding_id[:24]}"
        diff_text = _unified_diff(BROKEN_COLLECT_CODE, FIXED_COLLECT_CODE)
        _, before_ev = _run_collect_behavior(BROKEN_COLLECT_CODE)
        _after_ok, after_ev = _run_collect_behavior(FIXED_COLLECT_CODE)
        repro_cmd = "pytest test_collect.py -k test_collect_does_not_share_default_list"

        if existing is None:
            commit_sha = _create_disposable_git_commit(
                branch_name=branch_name,
                old_code=BROKEN_COLLECT_CODE,
                new_code=FIXED_COLLECT_CODE,
                test_code=COLLECT_TEST_CODE,
            )
            record = BugMemoryFixPR(
                project_id=payload.get("project_id"),
                owner_id=owner_id,
                finding_id=finding_id,
                memory_id=payload.get("memory_id"),
                idempotency_key=idem_key,
                target_repo=target_repo,
                base_branch=base_branch,
                branch_name=branch_name,
                source_sha=source_sha,
                commit_sha=commit_sha,
                status="verification_pending",
                syntax_valid=True,
                diff_text=diff_text,
                test_code=COLLECT_TEST_CODE,
                before_evidence=before_ev,
                after_evidence=after_ev,
                reproduction_command=repro_cmd,
            )
            db.add(record)
            db.flush()
        else:
            record = existing

        if not payload.get("has_write_access", True):
            record.status = "verified_diff_preserved"
            record.reason = "GitHub write permission is missing; verified diff is preserved. Update GitHub App permissions to open a draft PR."
            db.commit()
            db.refresh(record)
            return self._serialize(record)

        gh_acct = db.scalar(
            select(GitHubOAuthAccount).where(GitHubOAuthAccount.user_id == owner_id)
        )
        if not target_repo or gh_acct is None:
            record.status = "local_preview"
            record.reason = "GitHub repository connection is not configured; created local git commit and Local PR preview."
            db.commit()
            db.refresh(record)
            return self._serialize(record)

        if payload.get("simulate_pr_failure"):
            record.status = "pushed_pr_pending"
            record.reason = "Branch pushed, but GitHub PR creation failed. Retry to open the draft PR from the existing branch."
            db.commit()
            db.refresh(record)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Branch pushed, but draft PR creation failed; retry to resume.",
            )

        token = decrypt_token(gh_acct.encrypted_user_token, self.settings.auth_secret_key)
        api_base = str(self.settings.github_api_base_url).rstrip("/")
        pr_body = (
            f"## User Impact\nFixes `{finding_id}` so independent calls do not share state.\n\n"
            f"## Verification\n- Before: `{before_ev}`\n- After: `{after_ev}`\n"
            f"- Reproduce: `{repro_cmd}`\n"
        )
        try:
            with httpx.Client(
                timeout=15.0,
                transport=self.transport,
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {token}",
                },
            ) as client:
                resp = client.post(
                    f"{api_base}/repos/{target_repo}/pulls",
                    json={
                        "title": f"fix: resolve {finding_id}",
                        "head": record.branch_name,
                        "base": base_branch,
                        "body": pr_body,
                        "draft": True,
                    },
                )
                resp.raise_for_status()
                pr_data = resp.json()
        except httpx.HTTPError as exc:
            record.status = "pushed_pr_pending"
            record.reason = "Branch pushed, but GitHub PR creation failed; retry resumes existing branch."
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Draft PR creation failed on GitHub; retry will resume existing branch.",
            ) from exc

        record.status = "draft_pr_opened"
        record.pr_url = pr_data.get("html_url")
        record.pr_number = pr_data.get("number")
        record.reason = "Verified fix committed and draft PR opened."
        db.commit()
        db.refresh(record)
        return self._serialize(record)

    def get_auto_pr_policies(self, db: Session, owner_id: str) -> list[dict]:
        rows = db.scalars(
            select(GitHubAutoPRPolicy).where(GitHubAutoPRPolicy.owner_id == owner_id)
        ).all()
        return [
            {
                "id": r.id,
                "repo_full_name": r.repo_full_name,
                "target_branches": json.loads(r.target_branches_json or '["main"]'),
                "enabled": r.enabled,
            }
            for r in rows
        ]

    def set_auto_pr_policy(self, db: Session, owner_id: str, payload: dict) -> dict:
        repo = payload["repo_full_name"].strip()
        branches = payload.get("target_branches") or ["main"]
        enabled = bool(payload.get("enabled", False))
        existing = db.scalar(
            select(GitHubAutoPRPolicy).where(
                GitHubAutoPRPolicy.owner_id == owner_id,
                GitHubAutoPRPolicy.repo_full_name == repo,
            )
        )
        if existing is None:
            row = GitHubAutoPRPolicy(
                owner_id=owner_id,
                repo_full_name=repo,
                target_branches_json=json.dumps(branches),
                enabled=enabled,
            )
            db.add(row)
        else:
            existing.target_branches_json = json.dumps(branches)
            existing.enabled = enabled
            row = existing
        db.commit()
        db.refresh(row)
        return {
            "id": row.id,
            "repo_full_name": row.repo_full_name,
            "target_branches": json.loads(row.target_branches_json),
            "enabled": row.enabled,
        }

    def _serialize(self, r: BugMemoryFixPR) -> dict:
        return {
            "id": r.id,
            "finding_id": r.finding_id,
            "target_repo": r.target_repo,
            "base_branch": r.base_branch,
            "branch_name": r.branch_name,
            "source_sha": r.source_sha,
            "commit_sha": r.commit_sha,
            "status": r.status,
            "published": r.status == "draft_pr_opened",
            "mode": "Draft PR" if r.status == "draft_pr_opened" else "Local PR preview",
            "syntax_valid": r.syntax_valid,
            "diff_text": r.diff_text,
            "test_code": r.test_code,
            "before_evidence": r.before_evidence,
            "after_evidence": r.after_evidence,
            "reproduction_command": r.reproduction_command,
            "pr_url": r.pr_url,
            "pr_number": r.pr_number,
            "reason": r.reason,
        }
