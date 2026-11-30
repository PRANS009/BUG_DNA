"""Real database-backed dashboard analytics."""

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db import BugFingerprint, Project, ScanSession, User
from app.security.auth import get_current_user, get_db

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class DashboardSummary(BaseModel):
    total_projects: int
    total_scans: int
    total_scanned_files: int
    total_findings: int
    open_findings: int
    resolved_findings: int
    recurring_findings: int
    critical_findings: int
    high_findings: int
    code_health_score: float
    severity_distribution: dict[str, int]
    recent_scans: list[dict]


@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    projects = db.scalars(select(Project).where(Project.owner_id == user.id)).all()
    project_ids = [p.id for p in projects]
    if not project_ids:
        return DashboardSummary(
            total_projects=0,
            total_scans=0,
            total_scanned_files=0,
            total_findings=0,
            open_findings=0,
            resolved_findings=0,
            recurring_findings=0,
            critical_findings=0,
            high_findings=0,
            code_health_score=100.0,
            severity_distribution={
                "critical": 0,
                "high": 0,
                "medium": 0,
                "low": 0,
                "informational": 0,
            },
            recent_scans=[],
        )

    scans = db.scalars(
        select(ScanSession)
        .where(ScanSession.project_id.in_(project_ids))
        .order_by(ScanSession.started_at.desc())
    ).all()

    latest_files_by_project: dict[str, int] = {}
    for s in scans:
        if s.project_id not in latest_files_by_project:
            latest_files_by_project[s.project_id] = json.loads(s.summary_json).get(
                "total_files", 0
            )

    fps = db.scalars(
        select(BugFingerprint).where(BugFingerprint.project_id.in_(project_ids))
    ).all()

    open_fps = [fp for fp in fps if fp.status == "open"]
    resolved_fps = [fp for fp in fps if fp.status == "resolved"]
    recurring_fps = [fp for fp in open_fps if fp.occurrence_count > 1]

    dist = {"critical": 0, "high": 0, "medium": 0, "low": 0, "informational": 0}
    for fp in open_fps:
        if fp.severity in dist:
            dist[fp.severity] += 1

    # Deterministic code health score: 100 minus weighted open findings
    penalty = (
        dist["critical"] * 15
        + dist["high"] * 8
        + dist["medium"] * 3
        + dist["low"] * 1
    )
    health_score = max(0.0, round(100.0 - penalty, 1))

    recent = [
        {
            "id": s.id,
            "project_id": s.project_id,
            "status": s.status,
            "started_at": s.started_at.isoformat(),
            "summary": json.loads(s.summary_json),
        }
        for s in scans[:10]
    ]

    return DashboardSummary(
        total_projects=len(projects),
        total_scans=len(scans),
        total_scanned_files=sum(latest_files_by_project.values()),
        total_findings=len(open_fps),
        open_findings=len(open_fps),
        resolved_findings=len(resolved_fps),
        recurring_findings=len(recurring_fps),
        critical_findings=dist["critical"],
        high_findings=dist["high"],
        code_health_score=health_score,
        severity_distribution=dist,
        recent_scans=recent,
    )
