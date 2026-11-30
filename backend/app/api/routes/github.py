"""GitHub PR Guardian endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models.db import User
from app.security.auth import get_current_user, get_db
from app.services.github_service import PRAnalysisReport, PRAnalyzeRequest

router = APIRouter(prefix="/github", tags=["github"])


class GitHubConnectRequest(BaseModel):
    repo_full_name: str = Field(min_length=3, max_length=256)
    access_token: str = Field(min_length=8, max_length=512)


class PublishApprovalRequest(BaseModel):
    approved: bool = False


@router.post("/connect", status_code=201)
def connect_github(
    body: GitHubConnectRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.connect(
        db, user.id, body.repo_full_name, body.access_token
    )


@router.get("/integrations")
def list_integrations(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.list_integrations(db, user.id)


@router.post("/webhook")
async def github_webhook(
    request: Request,
    x_github_delivery: str | None = Header(default=None),
    x_github_event: str = Header(default="ping"),
    x_hub_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not request.app.state.settings.github_webhook_secret:
        raise HTTPException(503, "Webhook verification is not configured")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 1048576:
            raise HTTPException(413, "Webhook payload exceeds limit")
        payload.extend(chunk)
    return request.app.state.github.handle_webhook(
        db, x_github_delivery, x_github_event, payload, x_hub_signature_256
    )


@router.post("/pr/analyze", response_model=PRAnalysisReport)
def analyze_pr(
    body: PRAnalyzeRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return request.app.state.github.analyze_pr(db, user.id, body)


@router.post("/pr/{review_id}/publish", response_model=PRAnalysisReport)
def publish_pr_comments(
    review_id: UUID,
    body: PublishApprovalRequest,
    request: Request,
    user: User = Depends(get_current_user),
):
    return request.app.state.github.publish_comments(user.id, review_id, body.approved)
