"""Run the local BugDNA Python scanner from the command line."""

import argparse
import json
import os
import sys
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.scanner.analyzer import Analyzer
from app.scanner.discovery import EXCLUDED
from app.scanner.schemas import FileScanResult, ScanError


class CLISettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BUGDNA_", extra="ignore")
    workspace_root: Path
    max_file_size_bytes: int = Field(default=1_048_576, gt=0, le=4_194_304)
    extra_exclusions: list[str] = []


class Diagnostic(BaseModel):
    path: str
    message: str
    line: int | None = None
    column: int | None = None


class DuplicateBody(BaseModel):
    functions: list[dict]


class CLIReport(BaseModel):
    schema_version: str = "1.0"
    status: str
    counts: dict[str, int]
    files: list[dict]
    duplicate_bodies: list[DuplicateBody] = Field(default_factory=list)
    diagnostics: list[Diagnostic] = Field(default_factory=list)


def run_scan(target: str, settings: CLISettings) -> CLIReport:
    root = settings.workspace_root.expanduser().resolve(strict=True)
    relative = Path(target)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("target must be a relative path inside BUGDNA_WORKSPACE_ROOT")
    project = (root / relative).resolve(strict=True)
    if not project.is_relative_to(root):
        raise ValueError("target resolves outside BUGDNA_WORKSPACE_ROOT")
    if not project.is_dir():
        raise ValueError("target must be a directory")

    files, diagnostics = [], []
    discovered = 0
    excluded = EXCLUDED | {"build", "dist"} | set(settings.extra_exclusions)
    for directory, dirnames, filenames in os.walk(project, followlinks=False):
        current = Path(directory)
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in excluded and not (current / name).is_symlink()
        )
        for name in sorted(filenames):
            path = current / name
            if not name.endswith(".py") or path.is_symlink():
                continue
            relative_path = path.relative_to(project).as_posix()
            discovered += 1
            result = FileScanResult(path=relative_path)
            try:
                if path.stat().st_size > settings.max_file_size_bytes:
                    result.status = "skipped"
                    result.error = ScanError(path=relative_path, category="size", message="Source file exceeds configured size limit")
                else:
                    import tokenize
                    with tokenize.open(path) as source_file:
                        source = source_file.read(settings.max_file_size_bytes + 1)
                    if len(source.encode("utf-8")) > settings.max_file_size_bytes:
                        result.status = "skipped"
                        result.error = ScanError(path=relative_path, category="size", message="Source file exceeds configured size limit")
                    else:
                        import ast
                        tree = ast.parse(source, filename=relative_path)
                        Analyzer(result).visit(tree)
            except SyntaxError as exc:
                result.status = "failed"
                result.error = ScanError(path=relative_path, category="syntax", message=exc.msg, line=exc.lineno, column=exc.offset)
            except (OSError, UnicodeError, LookupError) as exc:
                result.status = "failed"
                result.error = ScanError(path=relative_path, category="io", message=type(exc).__name__)
            if result.error:
                diagnostics.append(Diagnostic(path=relative_path, message=result.error.message, line=result.error.line, column=result.error.column))
            files.append(result.model_dump(mode="json"))

    parsed = sum(f["status"] == "parsed" for f in files)
    failed = sum(f["status"] == "failed" for f in files)
    skipped = sum(f["status"] == "skipped" for f in files)
    groups = {}
    for file in files:
        for function in file["functions"]:
            if function.get("is_method") is False:
                continue
            node_text = function["qualified_name"]
            group = groups.setdefault((file["path"], node_text), [])
            group.append(function)
    return CLIReport(
        status="partial" if failed or skipped else "complete",
        counts={"discovered": discovered, "parsed": parsed, "failed": failed, "skipped": skipped},
        files=files,
        diagnostics=diagnostics,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan an authorized local Python project.")
    parser.add_argument("project")
    parser.add_argument("--format", choices=["json"], default="json")
    args = parser.parse_args()
    try:
        settings = CLISettings()
        report = run_scan(args.project, settings)
    except Exception as exc:  # noqa: BLE001 - CLI boundary returns a concise error instead of a traceback.
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(report.model_dump_json(indent=2))
    return 1 if report.status == "partial" else 0


if __name__ == "__main__":
    raise SystemExit(main())
