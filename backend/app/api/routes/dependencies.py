"""REST endpoints for static dependency and change-impact analysis."""

from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.intelligence.dependencies import DependencyGraphReport, analyze_dependencies

router = APIRouter(tags=["dependencies"])


@router.get("/scanner/scan/{scan_id}/dependencies")
def get_scan_dependencies(
    scan_id: UUID,
    request: Request,
    target_file: str | None = Query(default=None, max_length=512),
) -> DependencyGraphReport:
    """Return module, class, and function dependency graphs and optional impact analysis."""
    report = request.app.state.scanner.get(scan_id)
    return analyze_dependencies(report, target_file=target_file)
