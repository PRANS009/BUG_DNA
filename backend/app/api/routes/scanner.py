from uuid import UUID

from fastapi import APIRouter, Request

from app.scanner.schemas import ScannerHealthResponse, ScanReport, ScanRequest

router = APIRouter(prefix="/scanner", tags=["scanner"])


@router.get("/health")
def scanner_health() -> ScannerHealthResponse:
    return ScannerHealthResponse()


@router.post("/scan")
def start_scan(body: ScanRequest, request: Request) -> ScanReport:
    """Scan an authorized local project in a bounded worker slot."""
    return request.app.state.scanner.execute(body.project_path)


@router.get("/scan/{scan_id}")
def read_scan(scan_id: UUID, request: Request) -> ScanReport:
    return request.app.state.scanner.get(scan_id)
