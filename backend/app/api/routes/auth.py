"""Authentication endpoints: register, login, logout, and current user."""

import hashlib
import secrets
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.db import (
    AuditLog,
    GoogleOAuthAccount,
    PasswordResetToken,
    RevokedToken,
    User,
)
from app.security.auth import (
    bearer_scheme,
    create_access_token,
    get_current_user,
    get_db,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class PasswordRequest(BaseModel):
    @field_validator("password", check_fields=False)
    @classmethod
    def bcrypt_input_size(cls, value: str) -> str:
        if len(value.encode()) > 72:
            raise ValueError("Password exceeds bcrypt byte limit")
        return value


class RegisterRequest(PasswordRequest):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(PasswordRequest):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    is_active: bool


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


@router.post("/register", response_model=AuthResponse, status_code=201)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email is already registered"
        )
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email is already registered") from None
    db.add(
        AuditLog(
            user_id=user.id,
            action="register",
            resource_type="user",
            resource_id=user.id,
        )
    )
    db.commit()
    db.refresh(user)
    settings = request.app.state.settings
    token = create_access_token(
        user.id,
        settings.auth_secret_key,
        settings.auth_token_ttl_minutes,
        user.token_version,
    )
    return AuthResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
        ),
    )


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )
    settings = request.app.state.settings
    token = create_access_token(
        user.id,
        settings.auth_secret_key,
        settings.auth_token_ttl_minutes,
        user.token_version,
    )
    return AuthResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
        ),
    )


@router.post("/logout")
def logout(request: Request, user: User = Depends(get_current_user),
           credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme), db: Session = Depends(get_db)):
    claims = jwt.decode(credentials.credentials, request.app.state.settings.auth_secret_key, algorithms=["HS256"])
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= datetime.now(UTC)))
    db.merge(RevokedToken(digest=request.state.session_digest, expires_at=datetime.fromtimestamp(claims["exp"], UTC)))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(RevokedToken, request.state.session_digest) is None:
            raise
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
    )


_RESET_RATE_LOCK = Lock()
_RESET_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RESET_COOLDOWN_UNTIL: dict[str, float] = {}


def _check_reset_rate_limit(key: str, max_requests: int, window_seconds: int) -> None:
    now = datetime.now(UTC).timestamp()
    cutoff = now - window_seconds
    with _RESET_RATE_LOCK:
        bucket = _RESET_RATE_BUCKETS[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many password reset requests. Please try again later.",
                headers={"Retry-After": str(window_seconds)},
            )
        bucket.append(now)


def _check_reset_cooldown(email: str, cooldown_seconds: int) -> None:
    if cooldown_seconds <= 0:
        return
    now = datetime.now(UTC).timestamp()
    with _RESET_RATE_LOCK:
        until = _RESET_COOLDOWN_UNTIL.get(email, 0.0)
        if until > now:
            remaining = max(1, int(until - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {remaining}s before requesting another reset email.",
                headers={"Retry-After": str(remaining)},
            )
        _RESET_COOLDOWN_UNTIL[email] = now + cooldown_seconds


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        text = value.strip().lower()
        if "@" not in text or "." not in text.split("@", 1)[-1]:
            raise ValueError("Enter a valid email address")
        return text


class ForgotPasswordResponse(BaseModel):
    message: str
    cooldown_seconds: int = 60


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=1024)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    body: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)
):
    settings = request.app.state.settings
    if settings.mail_mode == "disabled" or (
        settings.mail_mode == "smtp" and not settings.smtp_host
    ):
        request.app.state.mail.send_password_reset("", "", settings.password_reset_ttl_minutes)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset email delivery is temporarily unavailable. Please try again later.",
        )

    email = body.email
    client_ip = request.client.host if request.client else "unknown"
    _check_reset_cooldown(email, settings.password_reset_cooldown_seconds)
    _check_reset_rate_limit(
        f"email:{email}",
        settings.password_reset_rate_limit_max,
        settings.password_reset_rate_limit_window_seconds,
    )
    _check_reset_rate_limit(
        f"ip:{client_ip}",
        settings.password_reset_rate_limit_max * 2,
        settings.password_reset_rate_limit_window_seconds,
    )

    user = db.scalar(select(User).where(User.email == email))
    now = datetime.now(UTC)
    raw_token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    if user is not None and user.is_active:
        expires_at = now + timedelta(minutes=settings.password_reset_ttl_minutes)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_digest=digest,
                expires_at=expires_at,
            )
        )
        db.add(
            AuditLog(
                user_id=user.id,
                action="password_reset_requested",
                resource_type="user",
                resource_id=user.id,
            )
        )
        db.commit()
        origin = str(settings.frontend_origin).rstrip("/")
        reset_url = f"{origin}/reset-password?token={raw_token}"
        delivered = request.app.state.mail.send_password_reset(
            user.email, reset_url, settings.password_reset_ttl_minutes
        )
        if not delivered:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Password reset email delivery is temporarily unavailable. Please try again later.",
            )
    else:
        hashlib.pbkdf2_hmac("sha256", email.encode("utf-8"), b"bugdna-reset", 1000)

    return ForgotPasswordResponse(
        message="If an account exists for this email, you’ll receive a password reset link.",
        cooldown_seconds=settings.password_reset_cooldown_seconds,
    )


@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest, db: Session = Depends(get_db)):
    digest = hashlib.sha256(body.token.encode("utf-8")).hexdigest()
    now = datetime.now(UTC)
    stmt = (
        update(PasswordResetToken)
        .where(
            PasswordResetToken.token_digest == digest,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .values(used_at=now)
    )
    res = db.execute(stmt)
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid, expired, or has already been used.",
        )

    token_row = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_digest == digest)
    )
    user = db.get(User, token_row.user_id) if token_row else None
    if user is None or not user.is_active:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid, expired, or has already been used.",
        )

    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.add(
        AuditLog(
            user_id=user.id,
            action="password_reset_completed",
            resource_type="user",
            resource_id=user.id,
        )
    )
    db.commit()
    return {"message": "Password updated. Sign in with your new password."}


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=20, max_length=8192)
    csrf_token: str = Field(min_length=16, max_length=2048)


def _issue_google_csrf(secret: str) -> tuple[str, str]:
    nonce = secrets.token_urlsafe(24)
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "purpose": "google_csrf",
            "nonce": nonce,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        secret,
        algorithm="HS256",
    )
    return token, nonce


def _verify_google_csrf(csrf_token: str, secret: str) -> str:
    try:
        payload = jwt.decode(csrf_token, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or expired CSRF token. Refresh and try again.",
        ) from exc
    if payload.get("purpose") != "google_csrf" or not payload.get("nonce"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF token.",
        )
    return str(payload["nonce"])


def _verify_google_id_token(
    credential: str, expected_audience: str, expected_nonce: str
) -> tuple[str, str, str]:
    try:
        idinfo = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            audience=expected_audience,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Google credential.",
        ) from exc

    if idinfo.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token issuer.",
        )
    if idinfo.get("aud") != expected_audience:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token audience.",
        )
    if not idinfo.get("email_verified"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google email must be verified.",
        )
    if idinfo.get("nonce") != expected_nonce:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Google sign-in CSRF check failed. Please try again.",
        )
    sub = str(idinfo.get("sub") or "").strip()
    email = str(idinfo.get("email") or "").strip().lower()
    name = str(idinfo.get("name") or email.split("@")[0]).strip()[:120]
    if not sub or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google credential is missing required identity claims.",
        )
    return sub, email, name


@router.get("/providers")
def auth_providers(request: Request):
    settings = request.app.state.settings
    csrf_token, nonce = _issue_google_csrf(settings.auth_secret_key)
    github_enabled = bool(
        settings.github_app_client_id and settings.github_app_client_secret
    )
    google_enabled = bool(settings.google_client_id)
    return {
        "github_enabled": github_enabled,
        "google_enabled": google_enabled,
        "google_client_id": settings.google_client_id or None,
        "google_csrf_token": csrf_token,
        "google_nonce": nonce,
    }


@router.post("/google", response_model=AuthResponse)
def google_sign_in(
    body: GoogleAuthRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    settings = request.app.state.settings
    if not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured on this server.",
        )
    expected_nonce = _verify_google_csrf(body.csrf_token, settings.auth_secret_key)
    sub, email, name = _verify_google_id_token(
        body.credential, settings.google_client_id, expected_nonce
    )

    google_acct = db.scalar(
        select(GoogleOAuthAccount).where(GoogleOAuthAccount.google_sub == sub)
    )
    if google_acct is not None:
        user = db.get(User, google_acct.user_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is disabled.",
            )
        if google_acct.email != email:
            google_acct.email = email
        db.add(
            AuditLog(
                user_id=user.id,
                action="login_google",
                resource_type="user",
                resource_id=user.id,
            )
        )
        db.commit()
    else:
        existing_email_user = db.scalar(select(User).where(User.email == email))
        if existing_email_user is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists. Sign in with your password to link Google.",
            )
        user = User(
            email=email,
            full_name=name or email.split("@")[0],
            password_hash=hash_password(secrets.token_urlsafe(32)),
        )
        db.add(user)
        db.flush()
        db.add(
            GoogleOAuthAccount(
                user_id=user.id,
                google_sub=sub,
                email=email,
            )
        )
        db.add(
            AuditLog(
                user_id=user.id,
                action="register_google",
                resource_type="user",
                resource_id=user.id,
            )
        )
        db.commit()
        db.refresh(user)

    token = create_access_token(
        user.id,
        settings.auth_secret_key,
        settings.auth_token_ttl_minutes,
        user.token_version,
    )
    return AuthResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
        ),
    )


@router.post("/google/link")
def link_google_account(
    body: GoogleAuthRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = request.app.state.settings
    if not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured on this server.",
        )
    expected_nonce = _verify_google_csrf(body.csrf_token, settings.auth_secret_key)
    sub, email, _ = _verify_google_id_token(
        body.credential, settings.google_client_id, expected_nonce
    )
    if email != user.email.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Google email does not match your signed-in BugDNA account.",
        )
    other = db.scalar(
        select(GoogleOAuthAccount).where(
            GoogleOAuthAccount.google_sub == sub,
            GoogleOAuthAccount.user_id != user.id,
        )
    )
    if other is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This Google account is already linked to another user.",
        )
    existing = db.scalar(
        select(GoogleOAuthAccount).where(GoogleOAuthAccount.user_id == user.id)
    )
    if existing is None:
        db.add(
            GoogleOAuthAccount(
                user_id=user.id,
                google_sub=sub,
                email=email,
            )
        )
    else:
        existing.google_sub = sub
        existing.email = email
    db.add(
        AuditLog(
            user_id=user.id,
            action="link_google",
            resource_type="user",
            resource_id=user.id,
        )
    )
    db.commit()
    return {"linked": True, "email": email}
