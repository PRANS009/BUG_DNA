from uuid import UUID

from fastapi import APIRouter, Request

from app.ai.service import Assistance, Question
from app.intelligence.root_cause import Explanation, explain
from app.scanner.exceptions import ProjectError

router = APIRouter(tags=["findings"])


def lookup(request, scan_id, finding_id):
    report = request.app.state.scanner.get(scan_id)
    for file in report.files:
        for finding in file.findings:
            if finding.occurrence_id == finding_id:
                return report, file, finding
    raise ProjectError(404, "Finding unavailable")


@router.post("/scanner/scan/{scan_id}/findings/{finding_id}/explain")
def root_cause(scan_id: UUID, finding_id: UUID, request: Request) -> Explanation:
    """Return a deterministic explanation backed by one specific occurrence."""
    return explain(*lookup(request, scan_id, finding_id))


@router.post("/scanner/scan/{scan_id}/findings/{finding_id}/assist")
def assist(
    scan_id: UUID, finding_id: UUID, question: Question, request: Request
) -> Assistance:
    """Request optional local model hypotheses for this occurrence."""
    return request.app.state.ai.assist(*lookup(request, scan_id, finding_id), question)
