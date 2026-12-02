"""Static Git-revision reviews used by the local CLI and GitHub Action."""

from __future__ import annotations

import fnmatch
import hashlib
import io
import re
import subprocess
import tokenize
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict, Field

from app.intelligence.comparison import ScanCoverage, compare_occurrences
from app.intelligence.rules.catalog import RULES
from app.scanner.parser import analyze_source
from app.scanner.schemas import FileScanResult, ScanError

DEFAULT_EXCLUSIONS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "site-packages",
    ".tox",
    ".nox",
}
SCHEMA_VERSION = "bugdna.pr-review.v1"


class GitRevisionError(ValueError):
    """A requested Git repository or revision is unavailable."""


class ReviewConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include: list[str] = Field(default_factory=lambda: ["*.py", "**/*.py"])
    exclude: list[str] = Field(default_factory=list)
    disabled_rules: list[str] = Field(default_factory=list)
    max_file_bytes: int = Field(default=1_048_576, ge=1, le=4_194_304)
    max_files: int = Field(default=5_000, ge=1, le=20_000)


class ReviewRevision(BaseModel):
    ref: str
    sha: str


class ReviewRename(BaseModel):
    previous_path: str
    current_path: str


class ReviewCoverage(BaseModel):
    discovered_files: int
    parsed_files: int
    failed_files: int
    skipped_files: int
    complete: bool
    errors: list[dict]


class ReviewLocation(BaseModel):
    path: str
    line: int
    end_line: int
    evidence: str


class ReviewFinding(BaseModel):
    id: str
    state: str
    rule_id: str
    title: str
    severity: str
    confidence: str
    path: str
    line: int | None
    end_line: int | None
    symbol: str | None
    evidence: str
    recommendation: str
    fingerprint: str
    explanation: str
    baseline: ReviewLocation | None = None
    current: ReviewLocation | None = None


class FixedSincePrevious(BaseModel):
    count: int
    findings: list[ReviewFinding]


class ReviewSummary(BaseModel):
    new: int = 0
    pre_existing: int = 0
    fixed_by_pr: int = 0
    needs_review: int = 0
    fixed_since_previous_review: int = 0


class PRReviewReport(BaseModel):
    schema_version: str = SCHEMA_VERSION
    repository: str
    pull_request_number: int | None
    target: ReviewRevision
    base: ReviewRevision
    head: ReviewRevision
    previous_head: ReviewRevision | None = None
    changed_files: list[str] = Field(default_factory=list)
    renames: list[ReviewRename] = Field(default_factory=list)
    analyzer: dict
    status: str
    summary: ReviewSummary
    coverage: dict[str, ReviewCoverage]
    findings: list[ReviewFinding]
    fixed_since_previous_review: FixedSincePrevious | None = None
    diagnostics: list[str] = Field(default_factory=list)


@dataclass
class RevisionResult:
    sha: str
    findings: list
    files: dict[str, str]
    coverage: ReviewCoverage


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        check=False,
    )
    if check and result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise GitRevisionError(detail or f"Git command failed: {args[0]}")
    return result


def _resolve_commit(repo: Path, ref: str) -> str:
    if not ref or ref.startswith("-") or "\x00" in ref:
        raise GitRevisionError("Revision must identify an available commit")
    result = _git(
        repo,
        "rev-parse",
        "--verify",
        "--end-of-options",
        f"{ref}^{{commit}}",
        check=False,
    )
    if result.returncode:
        raise GitRevisionError(f"Git revision is unavailable: {ref}")
    return result.stdout.decode("ascii", "strict").strip()


def _changed_paths(repo: Path, base_sha: str, head_sha: str):
    """Return changed relative paths and Git's unambiguous rename pairs."""
    raw = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--name-status",
        "-z",
        "--find-renames",
        base_sha,
        head_sha,
        "--",
    ).stdout
    fields = raw.split(b"\0")
    paths: set[str] = set()
    aliases = {}
    index = 0
    while index < len(fields) and fields[index]:
        status = fields[index].decode("ascii", "replace")
        index += 1
        if status.startswith(("R", "C")):
            if index + 1 >= len(fields):
                raise GitRevisionError("Git returned incomplete rename metadata")
            old = fields[index].decode("utf-8", "replace")
            new = fields[index + 1].decode("utf-8", "replace")
            index += 2
            paths.update((old, new))
            if status.startswith("R"):
                aliases[old] = new
        else:
            if index >= len(fields):
                raise GitRevisionError("Git returned incomplete changed-path metadata")
            paths.add(fields[index].decode("utf-8", "replace"))
            index += 1
    return sorted(paths), aliases


def _repo_identity(repo: Path) -> str:
    result = _git(repo, "remote", "get-url", "origin", check=False)
    if result.returncode == 0:
        raw = result.stdout.decode("utf-8", "replace").strip()
        match = re.search(
            r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", raw, re.IGNORECASE
        )
        if match:
            return match.group(1)
        # Never expose a local file remote or embedded URL credentials in the report.
    return f"local:{repo.name}"


def _read_config(repo: Path, revision: str, config_path: str | None) -> ReviewConfig:
    if not config_path:
        return ReviewConfig()
    pure = PurePosixPath(config_path)
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise ValueError("Configuration path must be relative to the repository")
    object_spec = f"{revision}:{pure.as_posix()}"
    if _git(repo, "cat-file", "-e", object_spec, check=False).returncode:
        return ReviewConfig()
    result = _git(repo, "show", object_spec, check=False)
    if result.returncode:
        raise ValueError("Could not read review configuration from target revision")
    try:
        import tomllib

        raw = tomllib.loads(result.stdout.decode("utf-8"))
        values = raw.get("tool", {}).get("bugdna", {})
        if not isinstance(values, dict):
            raise TypeError("[tool.bugdna] must be a TOML table")
        config = ReviewConfig.model_validate(values)
    except (UnicodeDecodeError, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid BugDNA config at {config_path}: {exc}") from None
    unknown_rules = set(config.disabled_rules) - set(RULES)
    if unknown_rules:
        raise ValueError(
            "Unknown disabled rule IDs: " + ", ".join(sorted(unknown_rules))
        )
    return config


def _eligible(path: str, config: ReviewConfig) -> bool:
    parts = PurePosixPath(path).parts
    if any(part in DEFAULT_EXCLUSIONS for part in parts[:-1]):
        return False
    if not any(fnmatch.fnmatchcase(path, pattern) for pattern in config.include):
        return False
    return not any(fnmatch.fnmatchcase(path, pattern) for pattern in config.exclude)


def _tree_entries(repo: Path, revision: str, config: ReviewConfig):
    tree = _git(repo, "ls-tree", "-r", "-z", "--full-tree", revision).stdout
    entries, diagnostics = [], []
    for record in tree.split(b"\0"):
        if not record:
            continue
        metadata, raw_path = record.split(b"\t", 1)
        mode, kind, object_id = metadata.decode("ascii").split(" ", 2)
        if not raw_path.endswith(b".py"):
            continue
        try:
            path = raw_path.decode("utf-8", "strict")
        except UnicodeDecodeError:
            diagnostics.append(
                {
                    "path": raw_path.decode("utf-8", "replace"),
                    "category": "encoding",
                    "message": "Repository path is not valid UTF-8",
                }
            )
            continue
        pure = PurePosixPath(path)
        if pure.is_absolute() or ".." in pure.parts or not _eligible(path, config):
            continue
        if mode == "120000" or kind != "blob":
            entries.append(
                (path, None, "symbolic_link" if mode == "120000" else "unsupported")
            )
        else:
            entries.append((path, object_id, None))
    entries.sort(key=lambda item: item[0])
    return entries, diagnostics


def _read_exact(stream, size: int, retain: bool) -> bytes:
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(min(65_536, remaining))
        if not chunk:
            raise GitRevisionError("Git returned a truncated source object")
        if retain:
            chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _scan_revision(repo: Path, revision: str, config: ReviewConfig) -> RevisionResult:
    entries, diagnostics = _tree_entries(repo, revision, config)
    discovered = len(entries) + len(diagnostics)
    files: dict[str, str] = {}
    findings = []
    parsed = failed = skipped = 0
    total_source_bytes = 0
    remaining = entries[: config.max_files]
    omitted = entries[config.max_files :]
    for path, _, kind in omitted:
        files[path] = "skipped"
        diagnostics.append(
            {
                "path": path,
                "category": "file_limit",
                "message": "Configured Python file limit reached",
            }
        )
        skipped += 1
    for path, _, kind in remaining:
        if kind:
            files[path] = "skipped"
            diagnostics.append(
                {
                    "path": path,
                    "category": "changed",
                    "message": "Git symbolic links and non-blob entries are not analyzed",
                }
            )
            skipped += 1

    blobs = [(path, oid) for path, oid, kind in remaining if kind is None]
    if blobs:
        process = subprocess.Popen(
            ["git", "-C", str(repo), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert process.stdin is not None and process.stdout is not None
        try:
            for path, object_id in blobs:
                process.stdin.write(object_id.encode("ascii") + b"\n")
                process.stdin.flush()
                header = process.stdout.readline().split()
                if len(header) != 3 or header[1] != b"blob":
                    raise GitRevisionError(f"Git could not read the source for {path}")
                size = int(header[2])
                available = (
                    size <= config.max_file_bytes
                    and total_source_bytes + size <= 256 * 1024 * 1024
                )
                data = _read_exact(process.stdout, size, available)
                if process.stdout.read(1) != b"\n":
                    raise GitRevisionError(
                        "Git returned an invalid source object boundary"
                    )
                total_source_bytes += size
                if not available:
                    files[path] = "skipped"
                    skipped += 1
                    diagnostics.append(
                        {
                            "path": path,
                            "category": "size",
                            "message": "Source file or total review byte budget exceeded",
                        }
                    )
                    continue
                file_result = FileScanResult(path=path, size_bytes=size)
                file_result.content_hash = hashlib.sha256(data).hexdigest()
                try:
                    encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
                    file_result.encoding = encoding
                    source = data.decode(encoding)
                    file_result.physical_lines = source.count("\n") + int(
                        bool(source) and not source.endswith("\n")
                    )
                    file_result = analyze_source(
                        source, file_result, config.disabled_rules
                    )
                except (SyntaxError, UnicodeError, LookupError):
                    file_result.status = "failed"
                    file_result.error = ScanError(
                        path=path,
                        category="encoding",
                        message="Invalid Python source encoding",
                    )
                files[path] = file_result.status
                if file_result.status == "parsed":
                    parsed += 1
                    findings.extend(file_result.findings)
                elif file_result.status == "skipped":
                    skipped += 1
                    diagnostics.append(
                        {
                            "path": path,
                            "category": file_result.error.category
                            if file_result.error
                            else "size",
                            "message": file_result.error.message
                            if file_result.error
                            else "Source was skipped",
                        }
                    )
                else:
                    failed += 1
                    if file_result.error:
                        diagnostics.append(
                            {
                                "path": path,
                                "category": file_result.error.category,
                                "message": file_result.error.message,
                                "line": file_result.error.line,
                                "column": file_result.error.column,
                            }
                        )
        finally:
            process.stdin.close()
            process.stdout.close()
            if process.wait() != 0:
                raise GitRevisionError("Git failed while reading revision source")
    complete = failed == 0 and skipped == 0 and not diagnostics
    coverage = ReviewCoverage(
        discovered_files=discovered,
        parsed_files=parsed,
        failed_files=failed,
        skipped_files=skipped,
        complete=complete,
        errors=diagnostics,
    )
    return RevisionResult(revision, findings, files, coverage)


def _location(finding):
    if finding is None:
        return None
    return {
        "path": finding.path,
        "line": finding.line,
        "end_line": finding.end_line,
        "evidence": finding.evidence,
    }


def _stable_finding_id(revision: str, finding, ordinal: int) -> str:
    identity = "\0".join(
        (revision, finding.path, finding.exact_fingerprint, str(ordinal))
    )
    return hashlib.sha256(identity.encode()).hexdigest()[:24]


def _render_decisions(decisions, revision: str, state_names: dict[str, str]):
    ordered = sorted(
        decisions,
        key=lambda d: (
            (d.current or d.baseline).path,
            (d.current or d.baseline).line,
            (d.current or d.baseline).rule_id,
        ),
    )
    seen = {}
    rendered = []
    for decision in ordered:
        finding = decision.current or decision.baseline
        group_key = (finding.path, finding.exact_fingerprint)
        ordinal = seen.get(group_key, 0)
        seen[group_key] = ordinal + 1
        rendered.append(
            ReviewFinding(
                id=_stable_finding_id(revision, finding, ordinal),
                state=state_names[decision.state],
                rule_id=finding.rule_id,
                title=finding.title,
                severity=finding.severity,
                confidence=finding.confidence,
                path=finding.path,
                line=finding.line,
                end_line=finding.end_line,
                symbol=finding.enclosing,
                evidence=finding.evidence,
                recommendation=finding.recommendation,
                fingerprint=finding.exact_fingerprint,
                explanation=decision.explanation,
                baseline=_location(decision.baseline),
                current=_location(decision.current),
            )
        )
    return rendered


def review_repository(
    repository: str | Path,
    base_ref: str,
    head_ref: str,
    previous_head_ref: str | None = None,
    pull_request_number: int | None = None,
    config_path: str | None = ".bugdna.toml",
) -> PRReviewReport:
    """Analyze exact Git objects without checking out or modifying the working tree."""
    repo = Path(repository).expanduser().resolve(strict=True)
    root = (
        _git(repo, "rev-parse", "--show-toplevel")
        .stdout.decode("utf-8", "strict")
        .strip()
    )
    repo = Path(root)
    target_sha = _resolve_commit(repo, base_ref)
    head_sha = _resolve_commit(repo, head_ref)
    merge_result = _git(repo, "merge-base", target_sha, head_sha, check=False)
    if merge_result.returncode:
        raise GitRevisionError("Target and head revisions have no Git merge base")
    merge_base_sha = merge_result.stdout.decode("ascii", "strict").strip()
    changed_files, rename_aliases = _changed_paths(repo, merge_base_sha, head_sha)
    renames = [
        ReviewRename(previous_path=old, current_path=new)
        for old, new in sorted(rename_aliases.items())
    ]
    config = _read_config(repo, merge_base_sha, config_path)
    base = _scan_revision(repo, merge_base_sha, config)
    head = _scan_revision(repo, head_sha, config)
    coverage_base = ScanCoverage(
        base.coverage.complete, base.files, config.model_dump()
    )
    coverage_head = ScanCoverage(
        head.coverage.complete, head.files, config.model_dump()
    )
    decisions = compare_occurrences(
        base.findings,
        head.findings,
        coverage_base,
        coverage_head,
        path_aliases=rename_aliases,
    )
    state_names = {
        "new": "new",
        "still_present": "pre_existing",
        "resolved": "fixed_by_pr",
        "needs_review": "needs_review",
    }
    findings = _render_decisions(decisions, head_sha, state_names)
    summary = ReviewSummary(
        new=sum(item.state == "new" for item in findings),
        pre_existing=sum(item.state == "pre_existing" for item in findings),
        fixed_by_pr=sum(item.state == "fixed_by_pr" for item in findings),
        needs_review=sum(item.state == "needs_review" for item in findings),
    )

    previous_revision = None
    previous_report = None
    if previous_head_ref:
        previous_sha = _resolve_commit(repo, previous_head_ref)
        ancestor = _git(
            repo, "merge-base", "--is-ancestor", previous_sha, head_sha, check=False
        )
        if ancestor.returncode:
            raise GitRevisionError(
                "Previous PR head must be an ancestor of the current head"
            )
        previous_revision = ReviewRevision(ref=previous_head_ref, sha=previous_sha)
        previous = _scan_revision(repo, previous_sha, config)
        _, previous_rename_aliases = _changed_paths(repo, previous_sha, head_sha)
        prior_decisions = compare_occurrences(
            previous.findings,
            head.findings,
            ScanCoverage(
                previous.coverage.complete, previous.files, config.model_dump()
            ),
            coverage_head,
            path_aliases=previous_rename_aliases,
        )
        fixed = [
            decision for decision in prior_decisions if decision.state == "resolved"
        ]
        previous_report = FixedSincePrevious(
            count=len(fixed),
            findings=_render_decisions(
                fixed,
                head_sha,
                {"resolved": "fixed_since_previous_review"},
            ),
        )
        summary.fixed_since_previous_review = len(fixed)

    diagnostics = []
    if (
        config_path
        and _git(
            repo, "cat-file", "-e", f"{merge_base_sha}:{config_path}", check=False
        ).returncode
        == 0
    ):
        changed = _git(
            repo,
            "diff",
            "--quiet",
            merge_base_sha,
            head_sha,
            "--",
            config_path,
            check=False,
        )
        if changed.returncode == 1:
            diagnostics.append(
                f"{config_path} changed in this PR; review policy from the merge base was used."
            )
    status = "partial" if not base.coverage.complete or not head.coverage.complete else "completed"
    if status == "completed" and not any(path.endswith(".py") for path in changed_files):
        status = "no_applicable_files"
        diagnostics.append("No Python source files changed between the merge base and pull request head.")
    return PRReviewReport(
        repository=_repo_identity(repo),
        pull_request_number=pull_request_number,
        target=ReviewRevision(ref=base_ref, sha=target_sha),
        base=ReviewRevision(ref="merge-base", sha=merge_base_sha),
        head=ReviewRevision(ref=head_ref, sha=head_sha),
        previous_head=previous_revision,
        changed_files=changed_files,
        renames=renames,
        analyzer={
            "engine": "python-ast+ruff",
            "scanner_version": "ast-1",
            "rules": sorted(set(RULES) - set(config.disabled_rules)),
            "disabled_rules": sorted(config.disabled_rules),
            "config_source": f"{config_path}@{merge_base_sha[:12]}"
            if config_path
            else "defaults",
        },
        status=status,
        summary=summary,
        coverage={"base": base.coverage, "head": head.coverage},
        findings=findings,
        fixed_since_previous_review=previous_report,
        diagnostics=diagnostics,
    )


def _md_escape(value: str) -> str:
    value = value.replace("`", "ˋ").replace("\n", " ").replace("\r", " ")
    return re.sub(r"([\\|*_{}\[\]<>])", r"\\\1", value)


def render_markdown(report: PRReviewReport, finding_limit: int = 10) -> str:
    """Render safe, short reviewer output while keeping all evidence in JSON."""
    summary = report.summary
    lines = [
        "<!-- bugdna-pr-review -->",
        "## BugDNA AI review",
        f"**Status:** {report.status} · **Repository:** `{_md_escape(report.repository)}`",
        f"**PR:** {report.pull_request_number or 'local'} · **Base:** `{report.base.sha[:12]}` → **Head:** `{report.head.sha[:12]}`",
        f"**New:** {summary.new} · **Pre-existing:** {summary.pre_existing} · **Fixed by PR:** {summary.fixed_by_pr} · **Needs review:** {summary.needs_review}",
    ]
    if summary.fixed_since_previous_review:
        lines.append(
            f"**Fixed since previous review:** {summary.fixed_since_previous_review}"
        )
    errors = [
        error for coverage in report.coverage.values() for error in coverage.errors
    ]
    if errors:
        lines.extend(["", "### Incomplete analysis"])
        for error in errors[:5]:
            lines.append(
                f"- `{_md_escape(error['path'])}`: {_md_escape(error['message'])}"
            )
    actionable = [
        item for item in report.findings if item.state in {"new", "needs_review"}
    ]
    actionable.sort(
        key=lambda item: (
            {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}.get(
                item.severity, 5
            ),
            item.path,
            item.line or 0,
        )
    )
    if actionable:
        lines.extend(["", "### New findings and review items"])
        for item in actionable[:finding_limit]:
            loc = f"{item.path}:{item.line}" if item.line else item.path
            lines.append(
                f"- **{item.severity.upper()} · {item.rule_id}** `{_md_escape(loc)}` — {_md_escape(item.title)}. {_md_escape(item.recommendation)}"
            )
    elif report.status == "no_applicable_files":
        lines.extend(["", "No Python source files changed in this pull request."])
    else:
        lines.extend(["", "No new findings require attention in this comparison."])
    old = [item for item in report.findings if item.state == "pre_existing"]
    if old:
        lines.extend(
            [
                "",
                f"### Pre-existing findings ({len(old)})",
                "These were already present at the PR merge base.",
            ]
        )
        for item in old[: min(finding_limit, 5)]:
            lines.append(
                f"- `{_md_escape(item.path)}:{item.line}` · {item.rule_id} · {_md_escape(item.title)}"
            )
    fixed = [item for item in report.findings if item.state == "fixed_by_pr"]
    if fixed:
        lines.extend(["", f"### Findings absent from the PR head ({len(fixed)})"])
        for item in fixed[:5]:
            lines.append(
                f"- `{_md_escape(item.path)}:{item.line}` · {item.rule_id} · {_md_escape(item.title)}"
            )
    for message in report.diagnostics:
        lines.append(f"\n> {_md_escape(message)}")
    lines.extend(["", "Full evidence is available in the BugDNA JSON report artifact."])
    return "\n".join(lines) + "\n"


def render_text(report: PRReviewReport) -> str:
    return render_markdown(report).replace("**", "").replace("`", "")
