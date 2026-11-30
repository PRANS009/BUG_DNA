"""Project CRUD endpoints with per-user ownership enforcement."""

import json
from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db import AuditLog, Project, ProjectSetting, User
from app.security.auth import get_current_user, get_db, get_owned_project

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    local_path: str | None = Field(default=None, max_length=1024)
    repo_url: str | None = Field(default=None, max_length=512)


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    local_path: str | None = Field(default=None, max_length=1024)
    repo_url: str | None = Field(default=None, max_length=512)
    disabled_rules: list[str] | None = None
    ai_enabled: bool | None = None


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: str
    local_path: str | None
    repo_url: str | None
    created_at: datetime
    updated_at: datetime


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = Project(
        owner_id=user.id,
        name=body.name.strip(),
        description=body.description.strip(),
        local_path=body.local_path.strip() if body.local_path else None,
        repo_url=body.repo_url.strip() if body.repo_url else None,
    )
    db.add(project)
    db.flush()
    db.add(ProjectSetting(project_id=project.id))
    db.add(
        AuditLog(
            user_id=user.id,
            action="create",
            resource_type="project",
            resource_id=project.id,
        )
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        local_path=project.local_path,
        repo_url=project.repo_url,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    rows = db.scalars(
        select(Project)
        .where(Project.owner_id == user.id)
        .order_by(Project.created_at.desc())
    ).all()
    return [
        ProjectResponse(
            id=p.id,
            name=p.name,
            description=p.description,
            local_path=p.local_path,
            repo_url=p.repo_url,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in rows
    ]


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = get_owned_project(db, project_id, user.id)
    return ProjectResponse(
        id=p.id,
        name=p.name,
        description=p.description,
        local_path=p.local_path,
        repo_url=p.repo_url,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    body: ProjectUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = get_owned_project(db, project_id, user.id)
    if body.name is not None:
        p.name = body.name.strip()
    if body.description is not None:
        p.description = body.description.strip()
    if body.local_path is not None:
        p.local_path = body.local_path.strip() or None
    if body.repo_url is not None:
        p.repo_url = body.repo_url.strip() or None
    if p.settings and (body.disabled_rules is not None or body.ai_enabled is not None):
        if body.disabled_rules is not None:
            p.settings.disabled_rules_json = json.dumps(body.disabled_rules)
        if body.ai_enabled is not None:
            p.settings.ai_enabled = body.ai_enabled
    db.commit()
    db.refresh(p)
    return ProjectResponse(
        id=p.id,
        name=p.name,
        description=p.description,
        local_path=p.local_path,
        repo_url=p.repo_url,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = get_owned_project(db, project_id, user.id)
    db.delete(p)
    db.commit()
