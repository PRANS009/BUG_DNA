from contextlib import closing
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

from app.scanner.discovery import EXCLUDED, discover, project_directory
from app.scanner.exceptions import ResourceLimit
from app.scanner.parser import scan_file
from app.scanner.schemas import ScanError, ScanReport, ScanSummary


def summarize(files):
    summary = ScanSummary(total_files=len(files))
    for file in files:
        if file.status == "parsed":
            summary.parsed_files += 1
        elif file.status == "skipped":
            summary.skipped_files += 1
        else:
            summary.failed_files += 1
        summary.total_lines += file.physical_lines
        summary.total_functions += len(file.functions)
        summary.total_classes += len(file.classes)
        summary.total_imports += len(file.imports)
        summary.total_calls += len(file.calls)
        summary.async_functions += sum(item.is_async for item in file.functions)
        summary.nested_functions += sum(item.is_nested for item in file.functions)
        summary.total_methods += sum(item.is_method for item in file.functions)
    return summary


def scan(project, settings):
    """Inspect a single authorized tree with cooperative time and serialized report budgets."""
    started = datetime.now(UTC)
    start_time = monotonic()
    deadline = start_time + settings.scanner_timeout_seconds
    files, errors = [], []
    remaining = (
        settings.scanner_max_report_bytes - 2048
    )  # Metadata and terminal scope diagnostic.
    omitted = 0

    def check_time():
        if monotonic() >= deadline:
            raise ResourceLimit()

    def stop(category, message):
        errors.append(ScanError(path=".", category=category, message=message))

    excluded = EXCLUDED.union(settings.scanner_extra_exclusions)
    with (
        project_directory(project, settings.scanner_authorized_roots) as fd,
        closing(discover(fd, excluded, check_time)) as entries,
    ):
        try:
            for entry in entries:
                if isinstance(entry, ScanError):
                    cost = len(entry.model_dump_json().encode()) + 1
                    if cost > remaining:
                        stop("report_limit", "Report byte limit reached")
                        break
                    errors.append(entry)
                else:
                    if len(files) >= settings.scanner_max_files:
                        omitted += 1
                        stop("file_limit", "File count limit reached")
                        break
                    file = scan_file(
                        *entry,
                        settings.scanner_max_file_size_bytes,
                        settings.disabled_rules,
                    )
                    cost = (
                        len(file.model_dump_json().encode())
                        + 1
                        + 64 * len(file.findings)
                    )
                    if file.error:
                        cost += len(file.error.model_dump_json().encode()) + 1
                    if cost > remaining:
                        omitted += 1
                        stop(
                            "report_limit",
                            "File metadata exceeds remaining report budget",
                        )
                        break
                    files.append(file)
                    if file.error:
                        errors.append(file.error)
                remaining -= cost
                check_time()
            check_time()
        except ResourceLimit:
            stop("timeout", "Scan deadline reached")
    summary = summarize(files)
    summary.total_files += omitted
    summary.skipped_files += omitted
    status = "completed" if not errors else ("partial" if files else "failed")
    return ScanReport(
        scan_id=uuid4(),
        scanner_version="ast-1",
        started_at=started,
        completed_at=datetime.now(UTC),
        duration_seconds=monotonic() - start_time,
        status=status,
        complete=not errors,
        summary=summary,
        files=files,
        errors=errors,
        limits={
            "max_files": settings.scanner_max_files,
            "max_file_size_bytes": settings.scanner_max_file_size_bytes,
            "timeout_seconds": settings.scanner_timeout_seconds,
            "max_report_bytes": settings.scanner_max_report_bytes,
            "max_ast_nodes": 20000,
            "max_directory_depth": 64,
        },
    )
