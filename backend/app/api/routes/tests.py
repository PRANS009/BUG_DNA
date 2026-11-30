"""REST endpoints for generating, reviewing, approving, and running regression tests."""

from uuid import UUID

from fastapi import APIRouter, Request

from app.services.test_service import RegressionTestProposal, TestGenerateRequest

router = APIRouter(tags=["tests"])


@router.post("/scanner/scan/{scan_id}/findings/{finding_id}/tests")
def generate_finding_tests(
    scan_id: UUID,
    finding_id: UUID,
    request: Request,
    body: TestGenerateRequest | None = None,
) -> RegressionTestProposal:
    """Generate a pytest regression test proposal for a finding."""
    return request.app.state.tests.generate(
        scan_id, finding_id, body.fix_id if body is not None else None
    )


@router.get("/tests")
def list_tests(request: Request) -> list[RegressionTestProposal]:
    """List generated regression test proposals."""
    return request.app.state.tests.list_tests()


@router.get("/tests/{test_id}")
def get_test(test_id: UUID, request: Request) -> RegressionTestProposal:
    """Fetch a regression test proposal by ID."""
    return request.app.state.tests.get(test_id)


@router.post("/tests/{test_id}/approve")
def approve_test(test_id: UUID, request: Request) -> RegressionTestProposal:
    """Explicitly approve a generated regression test before isolated execution."""
    return request.app.state.tests.approve(test_id)


@router.post("/tests/{test_id}/execute")
def execute_test(test_id: UUID, request: Request) -> RegressionTestProposal:
    """Execute an approved regression test inside an isolated runner if configured."""
    return request.app.state.tests.execute(test_id)
