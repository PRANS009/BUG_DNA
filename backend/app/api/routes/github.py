"""GitHub PR Guardian endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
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


class RemotePRAnalyzeRequest(BaseModel):
    repo_full_name: str = Field(min_length=3, max_length=256)
    pr_number: int = Field(ge=1)


@router.get("/status")
def github_status(request: Request):
    gh = request.app.state.github
    return {
        "webhook_configured": bool(request.app.state.settings.github_webhook_secret),
        "app_configured": gh.app_configured(),
        "app_slug": request.app.state.settings.github_app_slug or None,
        "manage_access_url": gh.manage_access_url(),
    }


class GitHubAuthStartRequest(BaseModel):
    next_path: str | None = Field(default=None, max_length=256)


class GitHubExchangeRequest(BaseModel):
    code: str = Field(min_length=8, max_length=256)


@router.post("/oauth/start")
def start_github_oauth(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.start_oauth(db, user.id, flow_type="link")


@router.post("/oauth/start-auth")
def start_github_auth(
    request: Request,
    body: GitHubAuthStartRequest | None = None,
    db: Session = Depends(get_db),
):
    return request.app.state.github.start_oauth(
        db,
        user_id=None,
        flow_type="auth",
        next_path=body.next_path if body else None,
    )


@router.post("/oauth/exchange")
def exchange_github_auth(
    body: GitHubExchangeRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    return request.app.state.github.exchange_oauth_code(db, body.code)


@router.get("/oauth/callback")
def github_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    installation_id: str | None = Query(default=None),
    setup_action: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = request.app.state.github.complete_oauth(
        db, code, state, installation_id, setup_action, error
    )
    return RedirectResponse(url=target, status_code=302)


@router.get("/account")
def get_github_account(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.get_account(db, user.id)


@router.delete("/account")
def disconnect_github_account(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.disconnect_account(db, user.id)


@router.get("/app/repositories")
def list_app_repositories(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.list_app_repositories(db, user.id)


@router.get("/repos/{owner}/{repo}/pulls")
def list_repo_pulls(
    owner: str,
    repo: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.list_open_pulls(db, user.id, f"{owner}/{repo}")


@router.post("/pr/analyze-remote", response_model=PRAnalysisReport)
def analyze_remote_pr(
    body: RemotePRAnalyzeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.analyze_remote_pr(
        db, user.id, body.repo_full_name, body.pr_number
    )


@router.get("/integrations")
def list_integrations(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request.app.state.github.list_integrations(db, user.id)


@router.get("/pr/reviews", response_model=list[PRAnalysisReport])
def list_pr_reviews(
    request: Request,
    user: User = Depends(get_current_user),
):
    return request.app.state.github.list_reviews(user.id)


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
