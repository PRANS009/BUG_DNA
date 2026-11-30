"""Safe code-patch generation, approval binding, application, and rollback."""

import ast
import difflib
import hashlib
import os
import re
import stat
from collections import OrderedDict
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from app.scanner.discovery import project_directory
from app.scanner.exceptions import ProjectError

FixStatus = Literal[
    "proposed",
    "approved",
    "rejected",
    "applied",
    "validation_failed",
    "tests_failed",
    "verified",
    "rolled_back",
]


class FixHistoryEntry(BaseModel):
    timestamp: datetime
    action: str
    status: FixStatus
    note: str = ""


class FixApproveRequest(BaseModel):
    diff_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class FixRejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class FixProposal(BaseModel):
    fix_id: UUID
    scan_id: UUID
    finding_id: UUID
    rule_id: str
    file_path: str
    status: FixStatus
    generation_method: Literal["deterministic", "ai_assisted", "manual_guidance"]
    explanation: str
    original_code: str
    suggested_code: str
    unified_diff: str
    base_file_hash: str
    diff_hash: str
    syntax_valid: bool
    validation_error: str | None = None
    applicable: bool = True
    created_at: datetime
    updated_at: datetime
    history: list[FixHistoryEntry] = Field(default_factory=list)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@contextmanager
def _patch_parent(project, path, roots):
    rel = Path(path)
    if rel.is_absolute() or not rel.name or ".." in rel.parts:
        raise ProjectError(400, "Invalid patch target")
    # Preserve the authorization boundary on the project itself.
    with project_directory(str(Path(project) / rel.parent), roots) as directory:
        yield directory, rel.name


def _read_patch_source(project, path, settings):
    with _patch_parent(project, path, settings.scanner_authorized_roots) as (directory, name):
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ProjectError(403, "Patch target must be a regular file")
                data = stream.read(settings.scanner_max_file_size_bytes + 1)
        except OSError:
            raise ProjectError(409, "Patch target unavailable") from None
        if len(data) > settings.scanner_max_file_size_bytes:
            raise ProjectError(413, "Patch target exceeds size limit")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise ProjectError(422, "Patch editing requires UTF-8 source") from None


def _replace_revision(project, path, settings, expected, replacement):
    with _patch_parent(project, path, settings.scanner_authorized_roots) as (directory, name):
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode):
                    raise ProjectError(409, "Target revision changed")
                current = stream.read(settings.scanner_max_file_size_bytes + 1)
        except OSError:
            raise ProjectError(409, "Patch target unavailable") from None
        if hashlib.sha256(current).hexdigest() != expected:
            raise ProjectError(409, "Target revision changed")
        tmp = f".bugdna-{uuid4().hex}.tmp"
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(replacement.encode("utf-8"))
                os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) & 0o777)
            latest = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (latest.st_ino, latest.st_ctime_ns) != (info.st_ino, info.st_ctime_ns):
                raise ProjectError(409, "Target changed during replacement")
            os.replace(tmp, name, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(tmp, dir_fd=directory)
            except FileNotFoundError:
                pass


def _extract_snippet(lines: list[str], start_line: int, end_line: int) -> str:
    lo = max(0, start_line - 1)
    hi = min(len(lines), max(start_line, end_line))
    return "".join(lines[lo:hi])


def _apply_deterministic_rewrite(
    source: str, rule_id: str, start_line: int, end_line: int
) -> tuple[str, str, str] | None:
    """Return (new_full_source, suggested_snippet, explanation) or None if manual."""
    lines = source.splitlines(keepends=True)
    if start_line < 1 or start_line > len(lines):
        return None
    idx = start_line - 1
    line = lines[idx]

    if rule_id == "BD103":
        # Bare except: -> except Exception:
        replaced = re.sub(r"^(\s*)except\s*:", r"\1except Exception:", line, count=1)
        if replaced != line:
            new_lines = list(lines)
            new_lines[idx] = replaced
            return (
                "".join(new_lines),
                replaced,
                "Replaced bare 'except:' with 'except Exception:' so SystemExit and KeyboardInterrupt are not swallowed.",
            )

    if rule_id == "BD106":
        # shell=True -> shell=False
        end_idx = min(len(lines), max(start_line, end_line))
        block = "".join(lines[idx:end_idx])
        replaced = re.sub(r"\bshell\s*=\s*True\b", "shell=False", block)
        if replaced != block:
            new_lines = list(lines)
            new_lines[idx:end_idx] = [replaced]
            return (
                "".join(new_lines),
                replaced,
                "Set shell=False on subprocess call to avoid shell command injection.",
            )

    if rule_id == "BD105":
        end_idx = min(len(lines), max(start_line, end_line))
        block = "".join(lines[idx:end_idx])
        if re.search(r"\beval\s*\(", block):
            replaced = re.sub(r"\beval\s*\(", "ast.literal_eval(", block, count=1)
            new_lines = list(lines)
            new_lines[idx:end_idx] = [replaced]
            has_ast = bool(re.search(r"^\s*import\s+ast\b", source, re.MULTILINE))
            if not has_ast:
                new_lines.insert(0, "import ast\n")
            return (
                "".join(new_lines),
                replaced,
                "Replaced dynamic eval() with ast.literal_eval() for safe literal parsing.",
            )

    if rule_id == "BD113":
        end_idx = min(len(lines), max(start_line, end_line))
        block = "".join(lines[idx:end_idx])
        if "mktemp(" in block:
            replaced = block.replace("mktemp(", "NamedTemporaryFile(", 1)
            new_lines = list(lines)
            new_lines[idx:end_idx] = [replaced]
            return (
                "".join(new_lines),
                replaced,
                "Replaced insecure tempfile.mktemp() with atomic NamedTemporaryFile().",
            )

    if rule_id == "BD101":
        # Mutable default argument in def/async def signature
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == start_line:
                all_args = list(node.args.posonlyargs) + list(node.args.args)
                defaults = node.args.defaults
                offset = len(all_args) - len(defaults)
                mut_params: list[tuple[str, str, ast.expr]] = []
                for i, default in enumerate(defaults):
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        param_name = all_args[offset + i].arg
                        empty_literal = (
                            "[]"
                            if isinstance(default, ast.List)
                            else "{}"
                            if isinstance(default, ast.Dict)
                            else "set()"
                        )
                        mut_params.append((param_name, empty_literal, default))
                if not mut_params:
                    break
                # Rewrite header lines and insert None checks at body start
                body_first = node.body[0]
                body_indent = " " * body_first.col_offset
                new_lines = list(lines)
                header_end = body_first.lineno - 1
                header_text = "".join(new_lines[idx:header_end])
                for param_name, empty_literal, _ in mut_params:
                    header_text = re.sub(
                        rf"(\b{re.escape(param_name)}\b(?:\s*:[^=,\)]+)?\s*=\s*)(?:\[\s*\]|\{{\s*\}}|set\(\s*\))",
                        r"\1None",
                        header_text,
                        count=1,
                    )
                guards = "".join(
                    f"{body_indent}if {p} is None:\n{body_indent}    {p} = {lit}\n"
                    for p, lit, _ in mut_params
                )
                new_lines[idx:header_end] = [header_text, guards]
                new_src = "".join(new_lines)
                return (
                    new_src,
                    header_text + guards,
                    "Replaced mutable default argument(s) with None and initialized fresh container(s) inside the function body.",
                )

    if rule_id == "F401" and re.fullmatch(r"\s*(?:from [\w.]+ )?import [\w.]+(?: as \w+)?\s*", line):
        new_lines = list(lines)
        del new_lines[idx]
        return "".join(new_lines), "", "Removed the single unused import."

    if rule_id == "F841":
        # Replace unused local assignment `x = expr` with `_ = expr` to preserve side effects
        m = re.match(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$", line)
        if m and m.group(2) != "_":
            replaced = f"{m.group(1)}_ = {m.group(3)}\n" if not m.group(3).endswith("\n") else f"{m.group(1)}_ = {m.group(3)}"
            new_lines = list(lines)
            new_lines[idx] = replaced
            return (
                "".join(new_lines),
                replaced,
                "Renamed unused local variable to '_' while preserving right-hand-side evaluation.",
            )

    return None


class FixService:
    """Manage patch proposals, explicit diff-bound approvals, applications, and rollbacks."""

    def __init__(self, settings, scan_service):
        self.settings = settings
        self.scan_service = scan_service
        self.lock = Lock()
        self.fixes: OrderedDict[UUID, dict] = OrderedDict()
        self.max_fixes = 200

    def _lookup_finding(self, scan_id: UUID, finding_id: UUID):
        report = self.scan_service.get(scan_id)
        project_path = self.scan_service.get_project_path(scan_id)
        for file_res in report.files:
            for finding in file_res.findings:
                if finding.occurrence_id == finding_id:
                    return report, project_path, file_res, finding
        raise ProjectError(404, "Finding unavailable")

    def generate(self, scan_id: UUID, finding_id: UUID) -> FixProposal:
        _, project_path, file_res, finding = self._lookup_finding(scan_id, finding_id)
        if not project_path:
            raise ProjectError(400, "Project path unavailable for this scan")
        source = _read_patch_source(project_path, finding.path, self.settings)
        base_hash = _sha256_text(source)
        if base_hash != file_res.content_hash:
            raise ProjectError(409, "Source changed since scan; rescan before proposing a patch")
        lines = source.splitlines(keepends=True)
        original_snippet = _extract_snippet(lines, finding.line, finding.end_line)

        rewritten = _apply_deterministic_rewrite(
            source, finding.rule_id, finding.line, finding.end_line
        )
        now = datetime.now(UTC)

        if rewritten is not None:
            new_source, suggested_snippet, explanation = rewritten
            method: Literal["deterministic", "ai_assisted", "manual_guidance"] = "deterministic"
            applicable = True
        else:
            new_source = source
            suggested_snippet = original_snippet
            explanation = (
                f"Manual review required for {finding.rule_id}: {finding.recommendation}"
            )
            method = "manual_guidance"
            applicable = False

        syntax_valid = True
        validation_error = None
        try:
            ast.parse(new_source)
        except SyntaxError as exc:
            syntax_valid = False
            validation_error = f"SyntaxError at line {exc.lineno}: {exc.msg}"
            applicable = False

        diff_lines = list(
            difflib.unified_diff(
                source.splitlines(keepends=True),
                new_source.splitlines(keepends=True),
                fromfile=f"a/{finding.path}",
                tofile=f"b/{finding.path}",
            )
        )
        unified_diff = "".join(diff_lines)
        diff_hash = _sha256_text(unified_diff)
        fix_id = uuid4()
        proposal = FixProposal(
            fix_id=fix_id,
            scan_id=scan_id,
            finding_id=finding_id,
            rule_id=finding.rule_id,
            file_path=finding.path,
            status="proposed" if syntax_valid else "validation_failed",
            generation_method=method,
            explanation=explanation,
            original_code=original_snippet,
            suggested_code=suggested_snippet,
            unified_diff=unified_diff,
            base_file_hash=base_hash,
            diff_hash=diff_hash,
            syntax_valid=syntax_valid,
            validation_error=validation_error,
            applicable=applicable and bool(unified_diff),
            created_at=now,
            updated_at=now,
            history=[
                FixHistoryEntry(
                    timestamp=now,
                    action="proposed",
                    status="proposed" if syntax_valid else "validation_failed",
                    note=f"Generated via {method}",
                )
            ],
        )

        with self.lock:
            while len(self.fixes) >= self.max_fixes:
                self.fixes.popitem(last=False)
            self.fixes[fix_id] = {
                "proposal": proposal,
                "project_path": project_path,
                "new_source": new_source,
                "backup_source": source,
            }
        return proposal

    def list_fixes(self) -> list[FixProposal]:
        with self.lock:
            return [entry["proposal"] for entry in reversed(self.fixes.values())]

    def get(self, fix_id: UUID) -> FixProposal:
        with self.lock:
            entry = self.fixes.get(fix_id)
            if not entry:
                raise ProjectError(404, "Fix proposal unavailable")
            return entry["proposal"]

    def approve(self, fix_id: UUID, diff_hash: str) -> FixProposal:
        with self.lock:
            entry = self.fixes.get(fix_id)
            if not entry:
                raise ProjectError(404, "Fix proposal unavailable")
            prop: FixProposal = entry["proposal"]
            if prop.status != "proposed":
                raise ProjectError(409, f"Cannot approve fix in '{prop.status}' status")
            if not prop.applicable or not prop.syntax_valid:
                raise ProjectError(400, "Fix has no applicable validated patch")
            if diff_hash != prop.diff_hash:
                raise ProjectError(409, "Approval diff hash does not match proposed patch")
            current_hash = _sha256_text(_read_patch_source(entry["project_path"], prop.file_path, self.settings))
            if current_hash != prop.base_file_hash:
                raise ProjectError(
                    409,
                    "Source file changed since patch was proposed; generate a new fix preview",
                )
            now = datetime.now(UTC)
            updated = prop.model_copy(
                update={
                    "status": "approved",
                    "updated_at": now,
                    "history": [
                        *prop.history,
                        FixHistoryEntry(
                            timestamp=now,
                            action="approved",
                            status="approved",
                            note="Explicitly approved for exact diff hash",
                        ),
                    ],
                }
            )
            entry["proposal"] = updated
            return updated

    def reject(self, fix_id: UUID, reason: str | None = None) -> FixProposal:
        with self.lock:
            entry = self.fixes.get(fix_id)
            if not entry:
                raise ProjectError(404, "Fix proposal unavailable")
            prop: FixProposal = entry["proposal"]
            if prop.status not in ("proposed", "approved"):
                raise ProjectError(409, f"Cannot reject fix in '{prop.status}' status")
            now = datetime.now(UTC)
            updated = prop.model_copy(
                update={
                    "status": "rejected",
                    "updated_at": now,
                    "history": [
                        *prop.history,
                        FixHistoryEntry(
                            timestamp=now,
                            action="rejected",
                            status="rejected",
                            note=reason or "Rejected by reviewer",
                        ),
                    ],
                }
            )
            entry["proposal"] = updated
            return updated

    def apply(self, fix_id: UUID) -> FixProposal:
        with self.lock:
            entry = self.fixes.get(fix_id)
            if not entry:
                raise ProjectError(404, "Fix proposal unavailable")
            prop: FixProposal = entry["proposal"]
            if prop.status != "approved":
                raise ProjectError(403, "Fix must be explicitly approved before applying")
            new_source = entry["new_source"]
            try:
                ast.parse(new_source)
            except SyntaxError as exc:
                now = datetime.now(UTC)
                updated = prop.model_copy(
                    update={
                        "status": "validation_failed",
                        "syntax_valid": False,
                        "validation_error": f"SyntaxError at line {exc.lineno}: {exc.msg}",
                        "updated_at": now,
                        "history": [
                            *prop.history,
                            FixHistoryEntry(
                                timestamp=now,
                                action="apply_failed",
                                status="validation_failed",
                                note="Patched source failed AST validation",
                            ),
                        ],
                    }
                )
                entry["proposal"] = updated
                raise ProjectError(422, "Patched source failed syntax validation")

            _replace_revision(entry["project_path"], prop.file_path, self.settings, prop.base_file_hash, new_source)
            now = datetime.now(UTC)
            updated = prop.model_copy(
                update={
                    "status": "applied",
                    "updated_at": now,
                    "history": [
                        *prop.history,
                        FixHistoryEntry(
                            timestamp=now,
                            action="applied",
                            status="applied",
                            note="Applied validated patch with backup preserved",
                        ),
                    ],
                }
            )
            entry["proposal"] = updated
            return updated

    def rollback(self, fix_id: UUID) -> FixProposal:
        with self.lock:
            entry = self.fixes.get(fix_id)
            if not entry:
                raise ProjectError(404, "Fix proposal unavailable")
            prop: FixProposal = entry["proposal"]
            if prop.status not in ("applied", "tests_failed", "verified"):
                raise ProjectError(409, f"Cannot rollback fix in '{prop.status}' status")
            _replace_revision(entry["project_path"], prop.file_path, self.settings,
                              _sha256_text(entry["new_source"]), entry["backup_source"])
            now = datetime.now(UTC)
            updated = prop.model_copy(
                update={
                    "status": "rolled_back",
                    "updated_at": now,
                    "history": [
                        *prop.history,
                        FixHistoryEntry(
                            timestamp=now,
                            action="rolled_back",
                            status="rolled_back",
                            note="Restored original source from preserved backup",
                        ),
                    ],
                }
            )
            entry["proposal"] = updated
            return updated
