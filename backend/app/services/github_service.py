"""GitHub PR Guardian: encrypted repo connections, webhook verification, and PR analysis."""

import base64
import hashlib
import hmac
import json
import re
import secrets
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from threading import Lock
from urllib.parse import urlencode
from uuid import UUID, uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.db import (
    AuditLog,
    GitHubIntegration,
    GitHubOAuthAccount,
    GitHubOAuthExchangeCode,
    GitHubOAuthState,
    User,
    WebhookDelivery,
)
from app.scanner.parser import analyze_source
from app.scanner.schemas import FileScanResult, ScanError
from app.security.auth import create_access_token, hash_password

REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _safe_next_path(next_path: str | None, default: str = "/dashboard") -> str:
    if not next_path or not next_path.startswith("/") or next_path.startswith("//"):
        return default
    return next_path[:256]


def encrypt_token(token: str, secret: str) -> str:
    key = hashlib.sha256(b"bugdna-github-v2:" + secret.encode()).digest()
    return "v2:" + Fernet(base64.urlsafe_b64encode(key)).encrypt(token.encode()).decode()


def decrypt_token(stored: str, secret: str) -> str:
    if not stored.startswith("v2:"):
        raise ValueError("Unsupported token encoding")
    key = hashlib.sha256(b"bugdna-github-v2:" + secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key)).decrypt(stored[3:].encode()).decode()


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
    """Manage GitHub App OAuth, repo connections, webhook deduplication, and PR review previews."""

    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self.lock = Lock()
        self.reviews: OrderedDict[tuple[str, UUID], PRAnalysisReport] = OrderedDict()

    def _github_client(self, token: str | None = None) -> httpx.Client:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "BugDNA-AI",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return httpx.Client(
            headers=headers,
            timeout=15.0,
            follow_redirects=False,
            trust_env=False,
            transport=self.transport,
        )

    def app_configured(self) -> bool:
        return bool(
            self.settings.github_app_client_id
            and self.settings.github_app_client_secret
        )

    def manage_access_url(self) -> str | None:
        if not self.settings.github_app_slug:
            return None
        return f"https://github.com/apps/{self.settings.github_app_slug}/installations/new"

    def start_oauth(
        self,
        db: Session,
        user_id: str | None,
        flow_type: str = "link",
        next_path: str | None = None,
    ) -> dict:
        if not self.app_configured():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GitHub App OAuth is not configured on this server.",
            )
        resolved_next = _safe_next_path(
            next_path, "/github" if flow_type == "link" else "/dashboard"
        )
        raw_state = secrets.token_urlsafe(32)
        digest = hashlib.sha256(raw_state.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        db.add(
            GitHubOAuthState(
                state_digest=digest,
                user_id=user_id,
                flow_type=flow_type,
                next_path=resolved_next,
                expires_at=now + timedelta(minutes=10),
            )
        )
        db.commit()
        oauth_base = str(self.settings.github_oauth_base_url).rstrip("/")
        params = urlencode(
            {
                "client_id": self.settings.github_app_client_id,
                "redirect_uri": self.settings.github_app_redirect_uri,
                "state": raw_state,
            }
        )
        return {"authorize_url": f"{oauth_base}/login/oauth/authorize?{params}"}

    def _resolve_github_email(
        self, gh: httpx.Client, api_base: str, gh_user: dict, gh_id: str, gh_login: str
    ) -> str:
        raw_email = gh_user.get("email")
        if isinstance(raw_email, str) and "@" in raw_email:
            return raw_email.strip().lower()
        try:
            emails_resp = gh.get(f"{api_base}/user/emails")
            if emails_resp.status_code == 200:
                emails = emails_resp.json()
                if isinstance(emails, list):
                    for item in emails:
                        if item.get("primary") and item.get("verified") and item.get("email"):
                            return str(item["email"]).strip().lower()
                    for item in emails:
                        if item.get("verified") and item.get("email"):
                            return str(item["email"]).strip().lower()
        except (httpx.HTTPError, ValueError):
            pass
        return f"{gh_id}+{gh_login}@users.noreply.github.com".lower()

    def complete_oauth(
        self,
        db: Session,
        code: str | None,
        state: str | None,
        installation_id: str | None,
        setup_action: str | None,
        error: str | None,
    ) -> str:
        frontend_origin = str(self.settings.frontend_origin).rstrip("/")
        frontend_gh = f"{frontend_origin}/github"
        frontend_login = f"{frontend_origin}/login"

        if not state:
            if error == "access_denied":
                return f"{frontend_gh}?github_status=cancelled"
            if error:
                return f"{frontend_gh}?github_status=error"
            return f"{frontend_gh}?github_status=invalid_state"

        digest = hashlib.sha256(state.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        res = db.execute(
            update(GitHubOAuthState)
            .where(
                GitHubOAuthState.state_digest == digest,
                GitHubOAuthState.used_at.is_(None),
                GitHubOAuthState.expires_at > now,
            )
            .values(used_at=now)
        )
        if res.rowcount != 1:
            db.rollback()
            return f"{frontend_gh}?github_status=invalid_state"

        state_row = db.get(GitHubOAuthState, digest)
        if state_row is None:
            db.rollback()
            return f"{frontend_gh}?github_status=invalid_state"

        flow_type = state_row.flow_type
        next_path = _safe_next_path(
            state_row.next_path, "/github" if flow_type == "link" else "/dashboard"
        )
        err_base = frontend_login if flow_type == "auth" else frontend_gh

        def _err_url(status_val: str) -> str:
            q: dict[str, str] = {"github_status": status_val}
            if flow_type == "auth":
                q["next"] = next_path
            return f"{err_base}?{urlencode(q)}"

        if error == "access_denied":
            db.commit()
            return _err_url("cancelled")
        if error:
            db.commit()
            return _err_url("error")
        if setup_action == "request":
            db.commit()
            return _err_url("pending_approval")
        if not code:
            db.commit()
            return _err_url("error")

        oauth_base = str(self.settings.github_oauth_base_url).rstrip("/")
        api_base = str(self.settings.github_api_base_url).rstrip("/")
        try:
            with self._github_client() as client:
                token_resp = client.post(
                    f"{oauth_base}/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={
                        "client_id": self.settings.github_app_client_id,
                        "client_secret": self.settings.github_app_client_secret,
                        "code": code,
                        "redirect_uri": self.settings.github_app_redirect_uri,
                    },
                )
                token_resp.raise_for_status()
                token_data = token_resp.json()
                user_token = token_data.get("access_token")
                if not user_token:
                    db.commit()
                    return _err_url("error")

            with self._github_client(user_token) as gh:
                user_resp = gh.get(f"{api_base}/user")
                user_resp.raise_for_status()
                gh_user = user_resp.json()
                gh_login = str(gh_user.get("login") or "")
                gh_id = str(gh_user.get("id") or "")
                if not gh_login or not gh_id:
                    db.commit()
                    return _err_url("error")

                inst_resp = gh.get(f"{api_base}/user/installations")
                inst_resp.raise_for_status()
                installations = inst_resp.json().get("installations", [])

                resolved_email = (
                    self._resolve_github_email(gh, api_base, gh_user, gh_id, gh_login)
                    if flow_type == "auth"
                    else ""
                )
        except (httpx.HTTPError, ValueError):
            db.commit()
            return _err_url("error")

        resolved_inst_id = installation_id or (
            str(installations[0]["id"]) if installations else None
        )
        encrypted = encrypt_token(user_token, self.settings.auth_secret_key)

        if flow_type == "link":
            if not state_row.user_id:
                db.commit()
                return f"{frontend_gh}?github_status=error"
            other_gh = db.scalar(
                select(GitHubOAuthAccount).where(
                    GitHubOAuthAccount.github_user_id == gh_id,
                    GitHubOAuthAccount.user_id != state_row.user_id,
                )
            )
            if other_gh is not None:
                db.commit()
                return f"{frontend_gh}?github_status=already_linked"

            existing = db.scalar(
                select(GitHubOAuthAccount).where(
                    GitHubOAuthAccount.user_id == state_row.user_id
                )
            )
            if existing is None:
                db.add(
                    GitHubOAuthAccount(
                        user_id=state_row.user_id,
                        github_username=gh_login,
                        github_user_id=gh_id,
                        encrypted_user_token=encrypted,
                        installation_id=resolved_inst_id,
                    )
                )
            else:
                existing.github_username = gh_login
                existing.github_user_id = gh_id
                existing.encrypted_user_token = encrypted
                existing.installation_id = resolved_inst_id
                existing.updated_at = now
            db.commit()
            return f"{frontend_gh}?github_status=connected"

        # Auth flow: sign in returning GitHub user or create new BugDNA user
        gh_acct = db.scalar(
            select(GitHubOAuthAccount).where(GitHubOAuthAccount.github_user_id == gh_id)
        )
        if gh_acct is not None:
            gh_acct.github_username = gh_login
            gh_acct.encrypted_user_token = encrypted
            gh_acct.installation_id = resolved_inst_id
            gh_acct.updated_at = now
            target_user_id = gh_acct.user_id
        else:
            existing_email_user = db.scalar(
                select(User).where(User.email == resolved_email)
            )
            if existing_email_user is not None:
                db.commit()
                return _err_url("link_required")

            gh_name = str(gh_user.get("name") or gh_login).strip()[:120] or gh_login
            new_user = User(
                email=resolved_email,
                full_name=gh_name,
                password_hash=hash_password(secrets.token_urlsafe(32)),
            )
            db.add(new_user)
            db.flush()
            db.add(
                AuditLog(
                    user_id=new_user.id,
                    action="register_github",
                    resource_type="user",
                    resource_id=new_user.id,
                )
            )
            db.add(
                GitHubOAuthAccount(
                    user_id=new_user.id,
                    github_username=gh_login,
                    github_user_id=gh_id,
                    encrypted_user_token=encrypted,
                    installation_id=resolved_inst_id,
                )
            )
            target_user_id = new_user.id

        raw_exchange = secrets.token_urlsafe(32)
        ex_digest = hashlib.sha256(raw_exchange.encode("utf-8")).hexdigest()
        db.add(
            GitHubOAuthExchangeCode(
                code_digest=ex_digest,
                user_id=target_user_id,
                next_path=next_path,
                expires_at=now + timedelta(minutes=2),
            )
        )
        db.commit()
        return f"{frontend_login}?{urlencode({'github_exchange': raw_exchange})}"

    def exchange_oauth_code(self, db: Session, code: str) -> dict:
        digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        res = db.execute(
            update(GitHubOAuthExchangeCode)
            .where(
                GitHubOAuthExchangeCode.code_digest == digest,
                GitHubOAuthExchangeCode.used_at.is_(None),
                GitHubOAuthExchangeCode.expires_at > now,
            )
            .values(used_at=now)
        )
        if res.rowcount != 1:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="GitHub sign-in expired or already used. Please try again.",
            )
        ex_row = db.get(GitHubOAuthExchangeCode, digest)
        user = db.get(User, ex_row.user_id) if ex_row is not None else None
        if ex_row is None or user is None or not user.is_active:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is unavailable.",
            )
        db.add(
            AuditLog(
                user_id=user.id,
                action="login_github",
                resource_type="user",
                resource_id=user.id,
            )
        )
        db.commit()
        token = create_access_token(
            user.id,
            self.settings.auth_secret_key,
            self.settings.auth_token_ttl_minutes,
            user.token_version,
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "is_active": user.is_active,
            },
            "next_path": _safe_next_path(ex_row.next_path, "/dashboard"),
        }

    def get_account(self, db: Session, user_id: str) -> dict:
        row = db.scalar(
            select(GitHubOAuthAccount).where(GitHubOAuthAccount.user_id == user_id)
        )
        if row is None:
            return {
                "connected": False,
                "github_username": None,
                "installation_id": None,
                "manage_access_url": self.manage_access_url(),
            }
        return {
            "connected": True,
            "github_username": row.github_username,
            "installation_id": row.installation_id,
            "manage_access_url": self.manage_access_url(),
        }

    def disconnect_account(self, db: Session, user_id: str) -> dict:
        db.execute(
            delete(GitHubOAuthAccount).where(GitHubOAuthAccount.user_id == user_id)
        )
        db.commit()
        return {"connected": False}

    def _require_oauth_token(self, db: Session, user_id: str) -> tuple[GitHubOAuthAccount, str]:
        row = db.scalar(
            select(GitHubOAuthAccount).where(GitHubOAuthAccount.user_id == user_id)
        )
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Connect your GitHub account first.",
            )
        try:
            token = decrypt_token(row.encrypted_user_token, self.settings.auth_secret_key)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Stored GitHub authorization is no longer valid. Please reconnect GitHub.",
            ) from exc
        return row, token

    def _fetch_installation_repos(
        self, gh: httpx.Client, api_base: str
    ) -> dict[str, dict]:
        repos_by_id: dict[str, dict] = {}
        inst_resp = gh.get(f"{api_base}/user/installations")
        if inst_resp.status_code == 401:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="GitHub authorization expired. Please reconnect GitHub.",
            )
        inst_resp.raise_for_status()
        for inst in inst_resp.json().get("installations", []):
            inst_id = inst.get("id")
            if not inst_id:
                continue
            for page in range(1, 11):
                r_resp = gh.get(
                    f"{api_base}/user/installations/{inst_id}/repositories",
                    params={"per_page": 100, "page": page},
                )
                if r_resp.status_code != 200:
                    break
                items = r_resp.json().get("repositories", [])
                for r in items:
                    full = r.get("full_name")
                    if not full:
                        continue
                    repo_id = str(r.get("id") or full)
                    owner = ((r.get("owner") or {}).get("login")) or full.split("/")[0]
                    name = r.get("name") or full.split("/")[-1]
                    repos_by_id[repo_id] = {
                        "id": repo_id,
                        "name": name,
                        "owner": owner,
                        "full_name": full,
                        "private": bool(r.get("private")),
                        "html_url": r.get("html_url") or f"https://github.com/{full}",
                        "default_branch": r.get("default_branch") or "main",
                        "via_installation": True,
                    }
                if len(items) < 100:
                    break
        return repos_by_id

    def list_app_repositories(self, db: Session, user_id: str) -> list[dict]:
        account, token = self._require_oauth_token(db, user_id)
        api_base = str(self.settings.github_api_base_url).rstrip("/")
        repos_by_id: dict[str, dict] = {}
        try:
            with self._github_client(token) as gh:
                # 1. Fetch public repositories for the authenticated GitHub user
                for page in range(1, 11):
                    pub_resp = gh.get(
                        f"{api_base}/users/{account.github_username}/repos",
                        params={"per_page": 100, "page": page, "sort": "updated"},
                    )
                    if pub_resp.status_code == 401:
                        raise HTTPException(
                            status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="GitHub authorization expired. Please reconnect GitHub.",
                        )
                    pub_resp.raise_for_status()
                    items = pub_resp.json()
                    if not isinstance(items, list):
                        break
                    for r in items:
                        if r.get("private"):
                            continue
                        full = r.get("full_name")
                        if not full:
                            continue
                        repo_id = str(r.get("id") or full)
                        owner = ((r.get("owner") or {}).get("login")) or full.split("/")[0]
                        name = r.get("name") or full.split("/")[-1]
                        repos_by_id[repo_id] = {
                            "id": repo_id,
                            "name": name,
                            "owner": owner,
                            "full_name": full,
                            "private": False,
                            "html_url": r.get("html_url") or f"https://github.com/{full}",
                            "default_branch": r.get("default_branch") or "main",
                            "via_installation": False,
                        }
                    if len(items) < 100:
                        break

                # 2. Merge installation repositories accessible to both user & app, deduplicated by repo ID
                inst_repos = self._fetch_installation_repos(gh, api_base)
                for repo_id, entry in inst_repos.items():
                    repos_by_id[repo_id] = entry
        except HTTPException:
            raise
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GitHub API temporarily unavailable.",
            ) from exc
        return sorted(repos_by_id.values(), key=lambda item: item["full_name"].lower())

    def _authorize_repo_access(
        self, gh: httpx.Client, api_base: str, repo: str
    ) -> None:
        inst_repos = self._fetch_installation_repos(gh, api_base)
        if any(item["full_name"].lower() == repo.lower() for item in inst_repos.values()):
            return
        meta_resp = gh.get(f"{api_base}/repos/{repo}")
        if meta_resp.status_code in (403, 404):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Repository is not accessible to your BugDNA GitHub connection.",
            )
        meta_resp.raise_for_status()
        if bool(meta_resp.json().get("private")):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Repository is not accessible to your BugDNA GitHub connection.",
            )

    def list_open_pulls(self, db: Session, user_id: str, repo_full_name: str) -> list[dict]:
        repo = repo_full_name.strip()
        if not REPO_PATTERN.match(repo):
            raise HTTPException(status_code=400, detail="Invalid repository name")
        _, token = self._require_oauth_token(db, user_id)
        api_base = str(self.settings.github_api_base_url).rstrip("/")
        try:
            with self._github_client(token) as gh:
                self._authorize_repo_access(gh, api_base, repo)
                resp = gh.get(
                    f"{api_base}/repos/{repo}/pulls",
                    params={"state": "open", "per_page": 30},
                )
                resp.raise_for_status()
                return [
                    {
                        "number": pr["number"],
                        "title": pr.get("title") or f"PR #{pr['number']}",
                        "head_sha": (pr.get("head") or {}).get("sha") or "",
                        "html_url": pr.get("html_url") or f"https://github.com/{repo}/pull/{pr['number']}",
                        "author": ((pr.get("user") or {}).get("login")) or "",
                    }
                    for pr in resp.json()
                ]
        except HTTPException:
            raise
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GitHub API temporarily unavailable.",
            ) from exc

    def analyze_remote_pr(
        self, db: Session, user_id: str, repo_full_name: str, pr_number: int
    ) -> PRAnalysisReport:
        repo = repo_full_name.strip()
        if not REPO_PATTERN.match(repo):
            raise HTTPException(status_code=400, detail="Invalid repository name")
        _, token = self._require_oauth_token(db, user_id)
        api_base = str(self.settings.github_api_base_url).rstrip("/")
        try:
            with self._github_client(token) as gh:
                self._authorize_repo_access(gh, api_base, repo)
                pr_resp = gh.get(f"{api_base}/repos/{repo}/pulls/{pr_number}")
                if pr_resp.status_code == 404:
                    raise HTTPException(status_code=404, detail="Pull request not found")
                pr_resp.raise_for_status()
                pr_data = pr_resp.json()
                head_sha = str((pr_data.get("head") or {}).get("sha") or "")

                files_resp = gh.get(
                    f"{api_base}/repos/{repo}/pulls/{pr_number}/files",
                    params={"per_page": 50},
                )
                files_resp.raise_for_status()
                changed: list[ChangedFileInput] = []
                for f in files_resp.json():
                    path = f.get("filename") or ""
                    if not path.endswith(".py") or f.get("status") == "removed":
                        continue
                    raw_resp = gh.get(
                        f"{api_base}/repos/{repo}/contents/{path}",
                        params={"ref": head_sha},
                        headers={"Accept": "application/vnd.github.raw+json"},
                    )
                    if raw_resp.status_code == 200 and len(raw_resp.text) <= 200000:
                        changed.append(ChangedFileInput(path=path, content=raw_resp.text))
        except HTTPException:
            raise
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GitHub API temporarily unavailable.",
            ) from exc

        return self._run_pr_analysis(repo, pr_number, head_sha, changed, user_id)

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
        return self._run_pr_analysis(
            req.repo_full_name.strip(),
            req.pr_number,
            req.commit_sha,
            req.changed_files,
            user_id,
        )

    def _run_pr_analysis(
        self,
        repo_full_name: str,
        pr_number: int,
        commit_sha: str,
        changed_files: list[ChangedFileInput],
        user_id: str,
    ) -> PRAnalysisReport:
        errors = []
        comments: list[PRCommentPreview] = []
        py_count = 0
        severities: set[str] = set()

        for item in changed_files:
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
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            commit_sha=commit_sha,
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

    def list_reviews(self, user_id: str) -> list[PRAnalysisReport]:
        with self.lock:
            return [
                report
                for (owner_id, _), report in reversed(self.reviews.items())
                if owner_id == user_id
            ]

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
