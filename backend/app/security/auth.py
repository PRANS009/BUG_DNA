"""Password hashing, JWT session tokens, and per-user resource authorization."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.models.db import Project, RevokedToken, User

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(
    user_id: str, secret_key: str, ttl_minutes: int, token_version: int = 1
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "ver": token_version,
        "jti": str(uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_access_token_payload(token: str, secret_key: str) -> tuple[str, int]:
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "iat"]},
        )
        sub = payload.get("sub")
        if not sub or payload.get("purpose") == "password_reset":
            raise ValueError("Missing subject")
        UUID(str(sub))
        ver = int(payload.get("ver", 1))
        return str(sub), ver
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


def decode_access_token(token: str, secret_key: str) -> str:
    sub, _ = decode_access_token_payload(token, secret_key)
    return sub


def create_reset_token(user_id: str, secret_key: str, ttl_minutes: int = 15) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "purpose": "password_reset",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_reset_token(token: str, secret_key: str) -> str:
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "iat"]},
        )
        if payload.get("purpose") != "password_reset":
            raise ValueError("Invalid token purpose")
        sub = payload.get("sub")
        if not sub:
            raise ValueError("Missing subject")
        UUID(str(sub))
        return str(sub)
    except (jwt.PyJWTError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        ) from exc


def get_db(request: Request):
    session = request.app.state.db_session_factory()
    try:
        yield session
    finally:
        session.close()


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    user_id, token_ver = decode_access_token_payload(
        credentials.credentials, request.app.state.settings.auth_secret_key
    )
    digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    if db.get(RevokedToken, digest) is not None:
        raise HTTPException(401, "Session expired")
    request.state.session_digest = digest
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account unavailable",
        )
    if token_ver != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired",
        )
    return user


def get_owned_project(db: Session, project_id: str, user_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.owner_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return project
