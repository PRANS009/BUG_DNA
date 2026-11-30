"""REST endpoints for generating, reviewing, applying, and rolling back patches."""

from uuid import UUID

from fastapi import APIRouter, Request

from app.services.fix_service import FixApproveRequest, FixProposal, FixRejectRequest

router = APIRouter(tags=["fixes"])


@router.post("/scanner/scan/{scan_id}/findings/{finding_id}/fix")
def generate_finding_fix(
    scan_id: UUID, finding_id: UUID, request: Request
) -> FixProposal:
    """Generate a safe, diff-bound patch proposal for a finding."""
    return request.app.state.fixes.generate(scan_id, finding_id)


@router.get("/fixes")
def list_fixes(request: Request) -> list[FixProposal]:
    """List recent patch proposals."""
    return request.app.state.fixes.list_fixes()


@router.get("/fixes/{fix_id}")
def get_fix(fix_id: UUID, request: Request) -> FixProposal:
    """Fetch a patch proposal by ID."""
    return request.app.state.fixes.get(fix_id)


@router.post("/fixes/{fix_id}/approve")
def approve_fix(
    fix_id: UUID, request: Request, body: FixApproveRequest
) -> FixProposal:
    """Explicitly approve a proposed patch bound to its diff and base file hash."""
    return request.app.state.fixes.approve(
        fix_id, body.diff_hash
    )


@router.post("/fixes/{fix_id}/reject")
def reject_fix(
    fix_id: UUID, request: Request, body: FixRejectRequest | None = None
) -> FixProposal:
    """Reject a proposed patch."""
    return request.app.state.fixes.reject(
        fix_id, body.reason if body is not None else None
    )


@router.post("/fixes/{fix_id}/apply")
def apply_fix(fix_id: UUID, request: Request) -> FixProposal:
    """Apply an explicitly approved, non-stale patch to the authorized file."""
    return request.app.state.fixes.apply(fix_id)


@router.post("/fixes/{fix_id}/rollback")
def rollback_fix(fix_id: UUID, request: Request) -> FixProposal:
    """Restore the original file content from backup."""
    return request.app.state.fixes.rollback(fix_id)
