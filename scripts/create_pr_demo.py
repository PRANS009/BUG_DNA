#!/usr/bin/env python3
"""Create a disposable Git PR fixture for the local BugDNA review CLI."""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

FIXED_DATE = "2026-01-01T00:00:00+00:00"


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def commit(repo: Path, message: str, minute: int) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "BugDNA Demo",
        "GIT_AUTHOR_EMAIL": "demo@example.test",
        "GIT_COMMITTER_NAME": "BugDNA Demo",
        "GIT_COMMITTER_EMAIL": "demo@example.test",
        "GIT_AUTHOR_DATE": f"2026-01-01T00:{minute:02d}:00+00:00",
        "GIT_COMMITTER_DATE": f"2026-01-01T00:{minute:02d}:00+00:00",
    }
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", message],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return git(repo, "rev-parse", "HEAD")


def write(repo: Path, relative: str, source: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", help="new, empty directory for the fixture Git repository")
    args = parser.parse_args()
    repo = Path(args.destination).expanduser().resolve()
    if repo.exists() and any(repo.iterdir()):
        parser.error("destination must be new or empty; existing files are never overwritten")
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "BugDNA Demo")
    git(repo, "config", "user.email", "demo@example.test")

    write(
        repo,
        "orders.py",
        "def normalize_items(items=[]):\n    return items\n\n"
        "def lookup(order_id):\n    try:\n        return order_id\n    except:\n        return None\n",
    )
    write(repo, "legacy.py", "def cached_orders(values=[]):\n    return values\n")
    base_sha = commit(repo, "base order service", 0)

    git(repo, "checkout", "-b", "feature/order-discount")
    write(
        repo,
        "orders.py",
        "# Discount logic\n# Added during this change\n\n"
        "def normalize_items(items=[]):\n    return items\n\n"
        "def lookup(order_id):\n    try:\n        return order_id\n    except:\n        return None\n\n"
        "def apply_discount(order, discounts=[]):\n    return order\n",
    )
    introduced_sha = commit(repo, "introduce discount handling", 1)
    git(repo, "branch", "demo/pr-before-fix", introduced_sha)

    write(
        repo,
        "orders.py",
        "# Discount logic\n# Added during this change\n\n"
        "def normalize_items(items=[]):\n    return items\n\n"
        "def lookup(order_id):\n    try:\n        return order_id\n    except:\n        return None\n\n"
        "def apply_discount(order, discounts=None):\n"
        "    if discounts is None:\n        discounts = []\n"
        "    return order\n",
    )
    fixed_sha = commit(repo, "fix mutable discount default", 2)

    git(repo, "checkout", "main")
    write(repo, "target_only.py", "eval('an unrelated target branch warning')\n")
    target_sha = commit(repo, "unrelated target update", 3)

    git(repo, "checkout", "-b", "demo/incomplete", introduced_sha)
    write(repo, "legacy.py", "def cached_orders(values=:\n    return values\n")
    incomplete_sha = commit(repo, "make a previously analyzed file invalid", 4)
    git(repo, "checkout", "feature/order-discount")

    print(f"Demo repository: {repo}")
    print(f"Merge-base source: {base_sha}")
    print(f"Target branch tip (includes unrelated commit): {target_sha}")
    print(f"PR introduction: {introduced_sha}")
    print(f"PR fix: {fixed_sha}")
    print(f"Incomplete analysis: {incomplete_sha}")
    print("Run from the BugDNA checkout after installing its local CLI:")
    print(f'bugdna review --repo "{repo}" --base main --head demo/pr-before-fix')
    print(
        f'bugdna review --repo "{repo}" --base main --head feature/order-discount '
        "--previous-head demo/pr-before-fix"
    )
    print(f'bugdna review --repo "{repo}" --base main --head demo/incomplete')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
