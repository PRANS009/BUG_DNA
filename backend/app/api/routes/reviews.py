"""Project-scoped ingestion and history for CI pull request reviews."""

import hashlib
import hmac
import json
import re
import secrets
from datetime import UTC, datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.db import AuditLog, Project, PullRequestReview, User
from app.review_engine import PRReviewReport
from app.security.auth import get_current_user, get_db, get_owned_project

router = APIRouter(tags=["pull-request-reviews"])
MAX_REPORT_BYTES = 2 * 1024 * 1024


class CITokenResponse(BaseModel):
    project_id: str
    token: str
    created_at: datetime


class ReviewListItem(BaseModel):
    id: str
    project_id: str
    repository: str
    pull_request_number: int
    schema_version: str
    base_sha: str
    head_sha: str
    previous_head_sha: str | None
    analysis_status: str
    publication_status: str
    summary: dict
    created_at: datetime


class ReviewDetail(ReviewListItem):
    report: dict


def _github_identity(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?", value):
        return value.removesuffix(".git").lower()
    ssh = re.fullmatch(
        r"git@github\.com:([^/]+)/([^/]+?)(?:\.git)?", value, re.IGNORECASE
    )
    if ssh:
        return f"{ssh.group(1)}/{ssh.group(2)}".lower()
    parsed = urlsplit(value)
    if parsed.hostname and parsed.hostname.lower() == "github.com":
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 2 and all(parts):
            return f"{parts[0]}/{parts[1].removesuffix('.git')}".lower()
    return None


def _review_values(review: PullRequestReview) -> ReviewListItem:
    return ReviewListItem(
        id=review.id,
        project_id=review.project_id,
        repository=review.repository,
        pull_request_number=review.pull_request_number,
        schema_version=review.schema_version,
        base_sha=review.base_sha,
        head_sha=review.head_sha,
        previous_head_sha=review.previous_head_sha,
        analysis_status=review.analysis_status,
        publication_status=review.publication_status,
        summary=json.loads(review.summary_json),
        created_at=review.created_at,
    )


async def _read_bounded_json(request: Request) -> dict:
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > MAX_REPORT_BYTES:
                raise HTTPException(status_code=413, detail="Review report exceeds the 2 MiB limit")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from None
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_REPORT_BYTES:
            raise HTTPException(status_code=413, detail="Review report exceeds the 2 MiB limit")
        chunks.append(chunk)
    try:
        payload = json.loads(b"".join(chunks))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="Invalid JSON review report") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Review report must be a JSON object")
    return payload


@router.post("/projects/{project_id}/ci-review-token", response_model=CITokenResponse)
def create_ci_review_token(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_owned_project(db, project_id, user.id)
    if not _github_identity(project.repo_url):
        raise HTTPException(
            status_code=409,
            detail="Set this project's GitHub repository URL before creating a CI token",
        )
    token = secrets.token_urlsafe(32)
    project.ci_review_token_hash = hashlib.sha256(token.encode()).hexdigest()
    db.add(
        AuditLog(
            user_id=user.id,
            action="rotate_ci_review_token",
            resource_type="project",
            resource_id=project.id,
        )
    )
    db.commit()
    return CITokenResponse(project_id=project.id, token=token, created_at=datetime.now(UTC))


@router.delete("/projects/{project_id}/ci-review-token", status_code=status.HTTP_204_NO_CONTENT)
def revoke_ci_review_token(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_owned_project(db, project_id, user.id)
    project.ci_review_token_hash = None
    db.add(
        AuditLog(
            user_id=user.id,
            action="revoke_ci_review_token",
            resource_type="project",
            resource_id=project.id,
        )
    )
    db.commit()


@router.post("/reviews/ingest")
async def ingest_ci_review(request: Request, db: Session = Depends(get_db)):
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 256:
        raise HTTPException(status_code=401, detail="Project CI token required")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    project = db.scalar(
        select(Project).where(Project.ci_review_token_hash == token_hash)
    )
    if project is None or not hmac.compare_digest(
        project.ci_review_token_hash or "", token_hash
    ):
        raise HTTPException(status_code=401, detail="Invalid project CI token")
    payload = await _read_bounded_json(request)
    try:
        report = PRReviewReport.model_validate(payload)
    except ValidationError:
        raise HTTPException(status_code=422, detail="Review report does not match the supported schema") from None
    if report.status not in {"completed", "partial", "no_applicable_files"}:
        raise HTTPException(status_code=422, detail="Unsupported review status")
    project_repo = _github_identity(project.repo_url)
    report_repo = _github_identity(report.repository)
    if not project_repo or report_repo != project_repo:
        raise HTTPException(status_code=403, detail="Report repository does not match the authorized project")
    if report.pull_request_number is None:
        raise HTTPException(status_code=422, detail="Report must identify a pull request")
    publication_status = request.headers.get(
        "x-bugdna-publication-status", "preview"
    ).lower()
    if publication_status not in {"preview", "published", "skipped", "failed"}:
        raise HTTPException(status_code=422, detail="Invalid publication status")
    config = {
        key: report.analyzer.get(key)
        for key in ("engine", "scanner_version", "rules", "disabled_rules")
    }
    config_hash = hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    existing = db.scalar(
        select(PullRequestReview).where(
            PullRequestReview.project_id == project.id,
            PullRequestReview.pull_request_number == report.pull_request_number,
            PullRequestReview.head_sha == report.head.sha,
            PullRequestReview.analyzer_config_hash == config_hash,
        )
    )
    if existing:
        if publication_status == "published" and existing.publication_status != "published":
            existing.publication_status = "published"
            db.commit()
        return {"review": _review_values(existing), "duplicate": True}
    serialized = report.model_dump_json()
    row = PullRequestReview(
        project_id=project.id,
        repository=report.repository,
        pull_request_number=report.pull_request_number,
        schema_version=report.schema_version,
        base_sha=report.base.sha,
        head_sha=report.head.sha,
        previous_head_sha=report.previous_head.sha if report.previous_head else None,
        analyzer_config_hash=config_hash,
        analysis_status=report.status,
        summary_json=json.dumps(report.summary.model_dump(), sort_keys=True),
        report_json=serialized,
        publication_status=publication_status,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(PullRequestReview).where(
                PullRequestReview.project_id == project.id,
                PullRequestReview.pull_request_number == report.pull_request_number,
                PullRequestReview.head_sha == report.head.sha,
                PullRequestReview.analyzer_config_hash == config_hash,
            )
        )
        if existing is None:
            raise HTTPException(status_code=409, detail="Concurrent review submission could not be reconciled") from None
        return {"review": _review_values(existing), "duplicate": True}
    db.refresh(row)
    return {"review": _review_values(row), "duplicate": False}


@router.get("/projects/{project_id}/reviews", response_model=list[ReviewListItem])
def list_project_reviews(
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid review pagination")
    reviews = db.scalars(
        select(PullRequestReview)
        .where(PullRequestReview.project_id == project_id)
        .order_by(PullRequestReview.created_at.desc(), PullRequestReview.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_review_values(review) for review in reviews]


@router.get(
    "/projects/{project_id}/reviews/{review_id}", response_model=ReviewDetail
)
def get_project_review(
    project_id: str,
    review_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    review = db.scalar(
        select(PullRequestReview).where(
            PullRequestReview.project_id == project_id,
            PullRequestReview.id == review_id,
        )
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Pull request review not found")
    return ReviewDetail(
        **_review_values(review).model_dump(), report=json.loads(review.report_json)
    )
