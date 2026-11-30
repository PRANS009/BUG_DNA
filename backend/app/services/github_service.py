"""GitHub PR Guardian: encrypted repo connections, webhook verification, and PR analysis."""

import base64
import hashlib
import hmac
import json
import re
from collections import OrderedDict
from datetime import UTC, datetime
from threading import Lock
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.db import GitHubIntegration, WebhookDelivery
from app.scanner.parser import analyze_source
from app.scanner.schemas import FileScanResult, ScanError

REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def encrypt_token(token: str, secret: str) -> str:
    key = hashlib.sha256(b"bugdna-github-v2:" + secret.encode()).digest()
    return "v2:" + Fernet(base64.urlsafe_b64encode(key)).encrypt(token.encode()).decode()


def verify_webhook_signature(
    payload: bytes, signature_header: str | None, secret: str
) -> bool:
    if not secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


class ChangedFileInput(BaseModel):
    path: str = Field(min_length=1, max_length=512)
    content: str = Field(max_length=200000)


class PRAnalyzeRequest(BaseModel):
    repo_full_name: str = Field(min_length=3, max_length=256)
    pr_number: int = Field(ge=1)
    commit_sha: str = Field(min_length=7, max_length=64)
    changed_files: list[ChangedFileInput] = Field(min_length=1, max_length=100)


class PRCommentPreview(BaseModel):
    path: str
    line: int
    rule_id: str
    severity: str
    body: str


class PRAnalysisReport(BaseModel):
    review_id: UUID
    repo_full_name: str
    pr_number: int
    commit_sha: str
    analyzed_python_files: int
    findings_count: int
    risk_level: str
    comments_preview: list[PRCommentPreview]
    comments_published: bool = False
    errors: list[ScanError] = Field(default_factory=list)
    approval_required: bool = True
    status: str = "preview_ready"
    created_at: datetime


class GitHubService:
    """Manage GitHub connections, webhook deduplication, and PR review previews."""

    def __init__(self, settings):
        self.settings = settings
        self.lock = Lock()
        self.reviews: OrderedDict[tuple[str, UUID], PRAnalysisReport] = OrderedDict()

    def connect(
        self, db: Session, user_id: str, repo_full_name: str, access_token: str
    ) -> dict:
        repo = repo_full_name.strip()
        if not REPO_PATTERN.match(repo):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Repository must be in owner/repo format",
            )
        encrypted = encrypt_token(access_token, self.settings.auth_secret_key)
        row = GitHubIntegration(
            user_id=user_id,
            repo_full_name=repo,
            encrypted_token=encrypted,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return {
            "id": row.id,
            "repo_full_name": row.repo_full_name,
            "created_at": row.created_at.isoformat(),
        }

    def list_integrations(self, db: Session, user_id: str) -> list[dict]:
        rows = db.scalars(
            select(GitHubIntegration).where(GitHubIntegration.user_id == user_id)
        ).all()
        return [
            {
                "id": r.id,
                "repo_full_name": r.repo_full_name,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def handle_webhook(
        self,
        db: Session,
        delivery_id: str | None,
        event_type: str,
        payload: bytes,
        signature_header: str | None,
    ) -> dict:
        if not verify_webhook_signature(
            payload, signature_header, self.settings.github_webhook_secret
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid webhook signature",
            )
        if not delivery_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing X-GitHub-Delivery header",
            )
        existing = db.get(WebhookDelivery, delivery_id)
        if existing is not None:
            return {
                "status": "duplicate",
                "delivery_id": delivery_id,
                "event_type": event_type,
            }
        try:
            body = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JSON webhook payload",
            ) from exc

        if not isinstance(body, dict):
            raise HTTPException(400, "Expected a JSON object")
        db.add(WebhookDelivery(delivery_id=delivery_id, event_type=event_type))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if db.get(WebhookDelivery, delivery_id) is None:
                raise
            return {"status": "duplicate", "delivery_id": delivery_id, "event_type": event_type}
        return {
            "status": "accepted",
            "delivery_id": delivery_id,
            "event_type": event_type,
            "action": body.get("action"),
        }

    def analyze_pr(self, db: Session, user_id: str, req: PRAnalyzeRequest) -> PRAnalysisReport:
        if not REPO_PATTERN.match(req.repo_full_name.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Repository must be in owner/repo format",
            )
        connection = db.scalar(select(GitHubIntegration.id).where(
            GitHubIntegration.user_id == user_id,
            GitHubIntegration.repo_full_name == req.repo_full_name.strip(),
        ))
        if connection is None:
            raise HTTPException(404, "Repository connection unavailable")
        errors = []
        comments: list[PRCommentPreview] = []
        py_count = 0
        severities: set[str] = set()

        for item in req.changed_files:
            if not item.path.endswith(".py"):
                continue
            file = analyze_source(item.content, FileScanResult(path=item.path), self.settings.disabled_rules)
            if file.error:
                errors.append(file.error)
                continue
            py_count += 1
            for f in file.findings:
                severities.add(f.severity)
                comments.append(
                    PRCommentPreview(
                        path=item.path,
                        line=f.line,
                        rule_id=f.rule_id,
                        severity=f.severity,
                        body=f"[{f.rule_id} · {f.severity.upper()}] {f.title}: {f.recommendation}",
                    )
                )

        if "critical" in severities:
            risk = "critical"
        elif "high" in severities:
            risk = "high"
        elif "medium" in severities:
            risk = "medium"
        else:
            risk = "low"

        review_id = uuid4()
        report = PRAnalysisReport(
            review_id=review_id,
            repo_full_name=req.repo_full_name.strip(),
            pr_number=req.pr_number,
            commit_sha=req.commit_sha,
            analyzed_python_files=py_count,
            findings_count=len(comments),
            errors=errors,
            risk_level=risk if not errors else "incomplete",
            comments_preview=comments,
            created_at=datetime.now(UTC),
        )
        with self.lock:
            while len(self.reviews) >= 100:
                self.reviews.popitem(last=False)
            self.reviews[user_id, review_id] = report
        return report

    def publish_comments(self, user_id: str, review_id: UUID, approved: bool) -> PRAnalysisReport:
        if not approved:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Explicit approval is required before publishing PR comments",
            )
        with self.lock:
            report = self.reviews.get((user_id, review_id))
            if report is None:
                raise HTTPException(status_code=404, detail="PR review not found")
            updated = report.model_copy(
                update={"comments_published": False, "status": "approved_dry_run"}
            )
            self.reviews[user_id, review_id] = updated
            return updated
