import hashlib
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request

from app.scanner.parser import analyze_source
from app.scanner.scanner_service import summarize
from app.scanner.schemas import (
    FileScanResult,
    ScannerHealthResponse,
    ScanReport,
    ScanRequest,
    SnippetScanRequest,
)

router = APIRouter(prefix="/scanner", tags=["scanner"])


@router.get("/health")
def scanner_health() -> ScannerHealthResponse:
    return ScannerHealthResponse()


@router.post("/scan")
def start_scan(body: ScanRequest, request: Request) -> ScanReport:
    """Scan an authorized local project in a bounded worker slot."""
    return request.app.state.scanner.execute(body.project_path)


@router.post("/snippet")
def scan_snippet(body: SnippetScanRequest, request: Request) -> ScanReport:
    """Safely parse and statically analyze an in-memory Python snippet without executing it."""
    name = body.filename.strip()
    if "/" in name or "\\" in name or ".." in name or not name.endswith(".py"):
        raise HTTPException(
            status_code=422, detail="Filename must be a single .py file name"
        )
    started = datetime.now(UTC)
    t0 = monotonic()
    settings = request.app.state.settings
    raw = body.code.encode("utf-8")
    source = body.code.replace("\r\n", "\n").replace("\r", "\n")
    initial = FileScanResult(
        path=name,
        size_bytes=len(raw),
        physical_lines=source.count("\n") + int(bool(source) and not source.endswith("\n")),
        encoding="utf-8",
        content_hash=hashlib.sha256(raw).hexdigest(),
    )
    result = analyze_source(source, initial, settings.disabled_rules)
    errors = [result.error] if result.error else []
    summary = summarize([result])
    status = "completed" if not errors else "partial"
    return ScanReport(
        scan_id=uuid4(),
        scanner_version="ast-1",
        started_at=started,
        completed_at=datetime.now(UTC),
        duration_seconds=round(monotonic() - t0, 4),
        status=status,
        complete=not errors,
        limits={"max_file_size_bytes": 32768, "max_files": 1},
        summary=summary,
        files=[result],
        errors=errors,
    )


@router.get("/scan/{scan_id}")
def read_scan(scan_id: UUID, request: Request) -> ScanReport:
    return request.app.state.scanner.get(scan_id)
