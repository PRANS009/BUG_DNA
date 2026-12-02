"""Command-line entry point for local BugDNA reviews."""

import argparse
import json
import sys
from pathlib import Path

from app.review_engine import (
    GitRevisionError,
    render_markdown,
    render_text,
    review_repository,
)


def _write(path: str | None, content: str) -> None:
    if path is None:
        print(content, end="")
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bugdna", description="Static Python pull request review"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    review = subparsers.add_parser(
        "review", help="compare Python findings across Git revisions"
    )
    review.add_argument("--repo", default=".", help="Git repository path")
    review.add_argument(
        "--base",
        required=True,
        help="target branch or revision; comparison uses its merge base with head",
    )
    review.add_argument("--head", required=True, help="exact commit under review")
    review.add_argument(
        "--previous-head", help="earlier PR head for fixed-since-last-review evidence"
    )
    review.add_argument("--pr-number", type=int)
    review.add_argument(
        "--config",
        default=".bugdna.toml",
        help="policy TOML read from the target merge base",
    )
    review.add_argument(
        "--no-config", action="store_true", help="use built-in defaults only"
    )
    review.add_argument(
        "--format", choices=("text", "json", "markdown"), default="text"
    )
    review.add_argument(
        "--output", help="write selected output to a file instead of stdout"
    )
    review.add_argument(
        "--json-output", help="also write the full versioned JSON report"
    )
    args = parser.parse_args(argv)

    try:
        report = review_repository(
            args.repo,
            args.base,
            args.head,
            previous_head_ref=args.previous_head,
            pull_request_number=args.pr_number,
            config_path=None if args.no_config else args.config,
        )
    except (GitRevisionError, OSError, ValueError) as exc:
        print(f"bugdna: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        rendered = (
            json.dumps(report.model_dump(mode="json"), sort_keys=True, indent=2) + "\n"
        )
    elif args.format == "markdown":
        rendered = render_markdown(report)
    else:
        rendered = render_text(report)
    _write(args.output, rendered)
    if args.json_output:
        _write(
            args.json_output,
            json.dumps(report.model_dump(mode="json"), sort_keys=True, indent=2) + "\n",
        )
    return 1 if report.status == "partial" else 0


if __name__ == "__main__":
    raise SystemExit(main())
