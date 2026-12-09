"""Bug Memory routes: bundled public demo and authenticated project memories."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db import BugMemory, User
from app.security.auth import get_current_user, get_db, get_owned_project

router = APIRouter(prefix="/bug-memory", tags=["bug-memory"])


class DemoCheckRequest(BaseModel):
    candidate_key: Literal["broken", "fixed", "unrelated"] = "broken"
    head_sha: str | None = Field(default=None, max_length=64)


class DemoCrossPathRequest(BaseModel):
    candidate_key: Literal["broken", "fixed", "unrelated"] = "broken"
    baseline_has_bulk: bool = True


class DemoReleaseCheckRequest(BaseModel):
    candidate_key: Literal["broken", "fixed", "unrelated"] = "broken"
    base_revision: str = Field(default="v1.4.2-fix", max_length=64)
    release_candidate_sha: str | None = Field(default=None, max_length=64)


class DraftFromReportRequest(BaseModel):
    report_text: str = Field(min_length=3, max_length=2000)


class BugMemoryConfirmRequest(BaseModel):
    expected_behavior: str | None = Field(default=None, max_length=2000)
    clarification_answer: str | None = Field(default=None, max_length=1000)
    regression_test_name: str | None = Field(default=None, max_length=200)
    regression_test_id: str | None = Field(default=None, max_length=64)


class BugMemoryReplayRequest(BaseModel):
    bad_revision: str = Field(default="bad", max_length=64)
    fixed_revision: str = Field(default="fixed", max_length=64)
    bad_status: Literal["passed", "failed", "skipped", "error", "unavailable"] | None = None
    fixed_status: Literal["passed", "failed", "skipped", "error", "unavailable"] | None = None
    bad_actual_output: str = Field(default="", max_length=4000)
    fixed_actual_output: str = Field(default="", max_length=4000)
    expected_output: str = Field(default="", max_length=4000)


class ProjectReleaseCheckRequest(BaseModel):
    base_revision: str = Field(default="main", max_length=64)
    release_candidate_sha: str = Field(default="HEAD", max_length=64)
    results_by_memory: dict[str, dict] = Field(default_factory=dict)


class BugMemoryCreateRequest(BaseModel):
    incident_title: str = Field(min_length=3, max_length=200)
    original_symptom: str = Field(min_length=3, max_length=2000)
    affected_behavior: str = Field(default="", max_length=2000)
    input_example: str = Field(default="", max_length=2000)
    observed_output: str = Field(default="", max_length=2000)
    expected_behavior: str = Field(min_length=3, max_length=2000)
    clarification_question: str = Field(default="", max_length=1000)
    clarification_answer: str = Field(default="", max_length=1000)
    source_fix_ref: str = Field(default="", max_length=255)
    source_bad_revision: str = Field(default="", max_length=64)
    source_fixed_revision: str = Field(default="", max_length=64)
    regression_test_name: str = Field(min_length=2, max_length=200)
    regression_test_id: str | None = Field(default=None, max_length=64)
    verify_command: str = Field(default="", max_length=512)


class BugMemoryCheckRequest(BaseModel):
    candidate_label: str = Field(default="Candidate change", max_length=120)
    baseline_revision: str = Field(default="baseline", max_length=64)
    candidate_revision: str = Field(default="candidate", max_length=64)
    baseline_status: Literal["passed", "failed", "skipped", "unavailable"] | None = None
    candidate_status: Literal["passed", "failed", "skipped", "unavailable"] | None = None
    expected_output: str = Field(default="", max_length=4000)
    actual_output: str = Field(default="", max_length=4000)
    reason: str = Field(default="", max_length=1000)


@router.get("/demo")
def get_demo(request: Request):
    svc = request.app.state.bug_memory
    return svc.run_demo_check(svc._last_demo_key)


@router.post("/demo/check")
def run_demo_check(body: DemoCheckRequest, request: Request):
    return request.app.state.bug_memory.run_demo_check(
        body.candidate_key, head_sha=body.head_sha
    )


@router.post("/demo/draft-from-report")
def demo_draft_from_report(body: DraftFromReportRequest, request: Request):
    return request.app.state.bug_memory.draft_from_report(body.report_text)


@router.get("/demo/replay")
def demo_replay(request: Request):
    return request.app.state.bug_memory.run_demo_replay()


@router.post("/demo/cross-path")
def demo_cross_path(body: DemoCrossPathRequest, request: Request):
    return request.app.state.bug_memory.run_demo_cross_path(
        candidate_key=body.candidate_key,
        baseline_has_bulk=body.baseline_has_bulk,
    )


@router.post("/demo/release-check")
def demo_release_check(body: DemoReleaseCheckRequest, request: Request):
    return request.app.state.bug_memory.run_demo_release_check(
        candidate_key=body.candidate_key,
        base_revision=body.base_revision,
        release_candidate_sha=body.release_candidate_sha,
    )


@router.post("/demo/fix-pr")
def demo_fix_pr(request: Request):
    return request.app.state.fix_pr.run_demo_fix_pr()


class FixAndOpenPRRequest(BaseModel):
    finding_id: str = Field(min_length=1, max_length=64)
    project_id: str | None = Field(default=None, max_length=64)
    memory_id: str | None = Field(default=None, max_length=36)
    target_repo: str = Field(default="", max_length=256)
    base_branch: str = Field(default="main", max_length=128)
    source_sha: str = Field(default="HEAD", max_length=64)
    expected_behavior_clear: bool = True
    clarification_question: str = Field(default="", max_length=500)
    runner_available: bool = True
    supported: bool = True
    unsupported_reason: str = Field(default="", max_length=500)
    has_write_access: bool = True
    simulate_pr_failure: bool = False


class AutoPRPolicyRequest(BaseModel):
    repo_full_name: str = Field(min_length=3, max_length=256)
    target_branches: list[str] = Field(default_factory=lambda: ["main"])
    enabled: bool = False


@router.post("/fix-and-open-pr")
def fix_and_open_pr(
    body: FixAndOpenPRRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.project_id:
        get_owned_project(db, body.project_id, user.id)
    return request.app.state.fix_pr.fix_and_open_pr(db, user.id, body.model_dump())


@router.get("/auto-pr-policy")
def get_auto_pr_policies(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.fix_pr.get_auto_pr_policies(db, user.id)


@router.post("/auto-pr-policy")
def set_auto_pr_policy(
    body: AutoPRPolicyRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.fix_pr.set_auto_pr_policy(db, user.id, body.model_dump())


@router.post("/draft-from-report")
def auth_draft_from_report(
    body: DraftFromReportRequest,
    request: Request,
    user: User = Depends(get_current_user),
):
    return request.app.state.bug_memory.draft_from_report(body.report_text)


@router.get("/projects/{project_id}/memories")
def list_project_memories(
    project_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    return request.app.state.bug_memory.list_memories(db, project_id, user.id)


@router.post("/projects/{project_id}/memories", status_code=201)
def create_project_memory(
    project_id: str,
    body: BugMemoryCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    return request.app.state.bug_memory.create_memory(
        db, project_id, user.id, body.model_dump()
    )


def _get_owned_memory(db: Session, memory_id: str, user_id: str) -> BugMemory:
    row = db.scalar(
        select(BugMemory).where(
            BugMemory.id == memory_id,
            BugMemory.owner_id == user_id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bug memory not found",
        )
    return row


@router.post("/memories/{memory_id}/check", status_code=201)
def check_memory(
    memory_id: str,
    body: BugMemoryCheckRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    memory = _get_owned_memory(db, memory_id, user.id)
    return request.app.state.bug_memory.run_memory_check(db, memory, body.model_dump())


@router.get("/memories/{memory_id}/checks")
def list_memory_checks(
    memory_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_owned_memory(db, memory_id, user.id)
    return request.app.state.bug_memory.list_checks(db, memory_id, user.id)


@router.post("/memories/{memory_id}/confirm")
def confirm_memory(
    memory_id: str,
    body: BugMemoryConfirmRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    memory = _get_owned_memory(db, memory_id, user.id)
    return request.app.state.bug_memory.confirm_memory(
        db, memory, body.model_dump()
    )


@router.post("/memories/{memory_id}/replay")
def replay_memory(
    memory_id: str,
    body: BugMemoryReplayRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    memory = _get_owned_memory(db, memory_id, user.id)
    return request.app.state.bug_memory.replay_memory(
        db, memory, body.model_dump()
    )


@router.post("/projects/{project_id}/release-check")
def release_check_project(
    project_id: str,
    body: ProjectReleaseCheckRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    return request.app.state.bug_memory.release_check_project(
        db, project_id, user.id, body.model_dump()
    )
