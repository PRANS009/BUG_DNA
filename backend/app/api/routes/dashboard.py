"""Real database-backed dashboard analytics."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.db import BugFinding, BugFingerprint, Project, ScanSession, User
from app.security.auth import get_current_user, get_db, get_owned_project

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

    project_names = {p.id: p.name for p in projects}
    recent = [
        {
            "id": s.id,
            "project_id": s.project_id,
            "project_name": project_names.get(s.project_id, "Project"),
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


class DashboardFindingItem(BaseModel):
    fingerprint_id: str
    finding_id: str | None
    scan_id: str | None
    project_id: str
    project_name: str
    rule_id: str
    title: str
    severity: str
    path: str
    line: int | None
    end_line: int | None
    exact_fingerprint: str
    lifecycle: str
    occurrence_count: int


class DashboardFindingsPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[DashboardFindingItem]


@router.get("/findings", response_model=DashboardFindingsPage)
def list_dashboard_findings(
    severity: str | None = Query(default=None),
    project_id: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List deduplicated open findings across the authenticated user's projects."""
    if project_id:
        get_owned_project(db, project_id, user.id)

    base = (
        select(BugFingerprint, Project.name)
        .join(Project, BugFingerprint.project_id == Project.id)
        .where(Project.owner_id == user.id, BugFingerprint.status == "open")
    )
    if project_id:
        base = base.where(BugFingerprint.project_id == project_id)

    valid_severities = {"critical", "high", "medium", "low", "informational"}
    if severity:
        requested = [s.strip().lower() for s in severity.split(",") if s.strip()]
        if any(s not in valid_severities for s in requested):
            raise HTTPException(status_code=422, detail="Invalid severity filter")
        if requested:
            base = base.where(BugFingerprint.severity.in_(requested))

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    sev_order = case(
        (BugFingerprint.severity == "critical", 0),
        (BugFingerprint.severity == "high", 1),
        (BugFingerprint.severity == "medium", 2),
        (BugFingerprint.severity == "low", 3),
        else_=4,
    )
    rows = db.execute(
        base.order_by(
            sev_order,
            BugFingerprint.last_seen_at.desc(),
            BugFingerprint.id.asc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()

    items: list[DashboardFindingItem] = []
    for fp, proj_name in rows:
        latest = db.execute(
            select(BugFinding)
            .join(ScanSession, BugFinding.scan_id == ScanSession.id)
            .where(BugFinding.fingerprint_id == fp.id)
            .order_by(ScanSession.started_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        items.append(
            DashboardFindingItem(
                fingerprint_id=fp.id,
                finding_id=latest.id if latest else None,
                scan_id=latest.scan_id if latest else None,
                project_id=fp.project_id,
                project_name=proj_name,
                rule_id=fp.rule_id,
                title=latest.title if latest else fp.rule_id,
                severity=fp.severity,
                path=fp.path,
                line=latest.line if latest else None,
                end_line=latest.end_line if latest else None,
                exact_fingerprint=fp.exact_fingerprint,
                lifecycle=latest.lifecycle if latest else "open",
                occurrence_count=fp.occurrence_count,
            )
        )

    return DashboardFindingsPage(
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )
