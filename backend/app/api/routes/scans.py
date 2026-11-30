"""Persistent scan orchestration, historical finding deduplication, and dependencies."""

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.intelligence.dependencies import analyze_dependencies
from app.intelligence.root_cause import explain
from app.models.db import (
    BugFinding,
    BugFingerprint,
    DependencyGraphRecord,
    FindingTriage,
    FindingTriageHistory,
    RootCauseReport,
    ScanErrorRecord,
    ScanFile,
    ScanSession,
    User,
)
from app.security.auth import get_current_user, get_db, get_owned_project

router = APIRouter(tags=["scans"])


class PersistentScanRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    project_path: str | None = Field(default=None, max_length=1024)


def _report_revision(report) -> str | None:
    entries = sorted((f.path, f.content_hash) for f in report.files if f.content_hash)
    if not entries:
        return None
    return (
        "sha256:"
        + hashlib.sha256(
            json.dumps(entries, separators=(",", ":")).encode()
        ).hexdigest()
    )


class ScanSessionResponse(BaseModel):
    id: str
    project_id: str
    scanner_version: str
    status: str
    complete: bool
    started_at: datetime
    completed_at: datetime
    duration_seconds: float
    snapshot_revision: str | None = None
    summary: dict
    history_summary: dict


class PersistentFindingResponse(BaseModel):
    id: str
    scan_id: str
    rule_id: str
    title: str
    description: str
    category: str
    severity: str
    confidence: str
    path: str
    line: int
    end_line: int
    column: int
    end_column: int
    enclosing: str | None
    evidence: str
    recommendation: str
    exact_fingerprint: str
    similarity_group: str
    lifecycle: str
    historical_occurrences: int


@router.post("/scans", response_model=ScanSessionResponse, status_code=201)
def run_persistent_scan(
    body: PersistentScanRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_owned_project(db, body.project_id, user.id)
    if (
        project.local_path
        and body.project_path
        and project.local_path != body.project_path
    ):
        raise HTTPException(409, "Scan path differs from the configured project")
    target_path = body.project_path or project.local_path
    if not target_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project has no configured local_path",
        )
    report = request.app.state.scanner.execute(target_path)
    scan_id = str(report.scan_id)
    now = datetime.now(UTC)

    session_row = ScanSession(
        id=scan_id,
        project_id=project.id,
        scanner_version=report.scanner_version,
        status=report.status,
        complete=report.complete,
        started_at=report.started_at,
        completed_at=report.completed_at,
        duration_seconds=report.duration_seconds,
        snapshot_revision=_report_revision(report),
        summary_json=report.summary.model_dump_json(),
        limits_json=json.dumps(report.limits),
        history_summary_json=json.dumps(report.history_summary),
        analysis_config_json=json.dumps(
            {
                "scanner_version": report.scanner_version,
                "disabled_rules": sorted(request.app.state.settings.disabled_rules),
                "rule_catalog_version": "builtin-1",
            }
        ),
    )
    db.add(session_row)

    db.flush()
    counts = Counter(
        (finding.exact_fingerprint, f.path)
        for f in report.files
        for finding in f.findings
    )
    records = {
        (row.exact_fingerprint, row.path): row
        for row in db.scalars(
            select(BugFingerprint).where(BugFingerprint.project_id == project.id)
        )
    }
    causes = []
    for f in report.files:
        db.add(
            ScanFile(
                scan_id=scan_id,
                path=f.path,
                size_bytes=f.size_bytes,
                physical_lines=f.physical_lines,
                status=f.status,
                encoding=f.encoding,
                content_hash=f.content_hash,
            )
        )
        for finding in f.findings:
            key = (finding.exact_fingerprint, finding.path)
            fp_row = records.get(key)
            if fp_row is None:
                fp_row = BugFingerprint(
                    project_id=project.id,
                    pattern_hash=finding.pattern_hash,
                    exact_fingerprint=finding.exact_fingerprint,
                    similarity_group=finding.similarity_group,
                    rule_id=finding.rule_id,
                    severity=finding.severity,
                    path=finding.path,
                    status="open",
                    occurrence_count=0,
                    first_seen_at=now,
                    last_seen_at=now,
                )
                db.add(fp_row)
                db.flush()
                records[key] = fp_row
            if counts[key] > 1 or fp_row.status == "ambiguous":
                lifecycle = "ambiguous"
                fp_row.status = "ambiguous"
                finding.historical_id = None
                finding.historical_occurrences = 0
            else:
                lifecycle = (
                    "reintroduced"
                    if fp_row.status == "resolved"
                    else ("recurring" if fp_row.occurrence_count else "new")
                )
                fp_row.status = "open"
                fp_row.occurrence_count += 1
                finding.historical_id = UUID(fp_row.id)
                finding.historical_occurrences = fp_row.occurrence_count
            fp_row.last_seen_at = now
            finding.lifecycle = lifecycle
            causes.append(
                RootCauseReport(
                    finding_id=str(finding.occurrence_id),
                    report_json=explain(report, f, finding).model_dump_json(),
                )
            )
            db.add(
                BugFinding(
                    id=str(finding.occurrence_id),
                    scan_id=scan_id,
                    fingerprint_id=None if lifecycle == "ambiguous" else fp_row.id,
                    rule_id=finding.rule_id,
                    title=finding.title,
                    description=finding.description,
                    category=finding.category,
                    severity=finding.severity,
                    confidence=finding.confidence,
                    path=finding.path,
                    line=finding.line,
                    end_line=finding.end_line,
                    column=finding.column,
                    end_column=finding.end_column,
                    enclosing=finding.enclosing,
                    evidence=finding.evidence,
                    recommendation=finding.recommendation,
                    detection_method=finding.detection_method,
                    analyzer_version=finding.analyzer_version,
                    exact_fingerprint=finding.exact_fingerprint,
                    similarity_group=finding.similarity_group,
                    lifecycle=lifecycle,
                    historical_occurrences=finding.historical_occurrences,
                )
            )

    # Mark previously open fingerprints absent only when scan is complete
    if report.complete:
        for key, row in records.items():
            if key not in counts and row.status == "open":
                row.status = "resolved"

    report.history_summary = dict(Counter(row.status for row in records.values()))
    session_row.history_summary_json = json.dumps(report.history_summary)
    db.flush()
    db.add_all(causes)

    for err in report.errors:
        db.add(
            ScanErrorRecord(
                scan_id=scan_id,
                path=err.path,
                category=err.category,
                message=err.message,
                line=err.line,
                column=err.column,
            )
        )

    dep_graph = analyze_dependencies(report)
    db.add(
        DependencyGraphRecord(scan_id=scan_id, graph_json=dep_graph.model_dump_json())
    )
    db.commit()

    return ScanSessionResponse(
        id=scan_id,
        project_id=project.id,
        scanner_version=report.scanner_version,
        status=report.status,
        complete=report.complete,
        started_at=report.started_at,
        completed_at=report.completed_at,
        duration_seconds=report.duration_seconds,
        snapshot_revision=session_row.snapshot_revision,
        summary=report.summary.model_dump(),
        history_summary=report.history_summary,
    )


@router.get("/projects/{project_id}/scans", response_model=list[ScanSessionResponse])
def list_project_scans(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    rows = db.scalars(
        select(ScanSession)
        .where(ScanSession.project_id == project_id)
        .order_by(ScanSession.started_at.desc())
    ).all()
    return [
        ScanSessionResponse(
            id=s.id,
            project_id=s.project_id,
            scanner_version=s.scanner_version,
            status=s.status,
            complete=s.complete,
            started_at=s.started_at,
            completed_at=s.completed_at,
            duration_seconds=s.duration_seconds,
            snapshot_revision=s.snapshot_revision,
            summary=json.loads(s.summary_json),
            history_summary=json.loads(s.history_summary_json),
        )
        for s in rows
    ]


COMPARISON_STATES = {"new", "still_present", "resolved", "needs_review"}
TRIAGE_STATES = {"open", "investigating", "accepted_risk", "false_positive"}


def _analysis_config(scan: ScanSession) -> dict | None:
    if not scan.analysis_config_json:
        return None
    try:
        value = json.loads(scan.analysis_config_json)
        return value if isinstance(value, dict) else None
    except (TypeError, json.JSONDecodeError):
        return None


def _finding_key(finding: BugFinding):
    return finding.path, finding.exact_fingerprint, finding.enclosing


def _coverage(
    scan: ScanSession,
    finding: BugFinding,
    files: dict[str, ScanFile],
    config: dict | None,
):
    if config is None:
        return False, "This scan predates stored analyzer coverage metadata."
    disabled = set(config.get("disabled_rules", []))
    if finding.rule_id in disabled:
        return False, f"Rule {finding.rule_id} was disabled in this scan."
    file = files.get(finding.path)
    if file is not None:
        if file.status != "parsed":
            return (
                False,
                f"{finding.path} was {file.status} and could not provide rule coverage.",
            )
        return True, f"{finding.path} was parsed and {finding.rule_id} was enabled."
    if scan.complete:
        return (
            True,
            f"The scan completed and {finding.path} was not present in its discovered source tree.",
        )
    return False, f"{finding.path} is absent from a partial scan; coverage is unknown."


def _triage_payload(db: Session, finding: BugFinding):
    if not finding.fingerprint_id:
        return None
    row = db.scalar(
        select(FindingTriage).where(
            FindingTriage.fingerprint_id == finding.fingerprint_id
        )
    )
    if row is None:
        return {"status": "open", "note": None, "updated_at": None, "actor_id": None}
    return {
        "status": row.status,
        "note": row.note,
        "updated_at": row.updated_at,
        "actor_id": row.actor_id,
    }


@router.get("/projects/{project_id}/comparison")
def compare_project_scans(
    project_id: str,
    baseline_scan_id: str | None = None,
    current_scan_id: str | None = None,
    state: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    path: str | None = Query(default=None, max_length=1024),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    scans = db.scalars(
        select(ScanSession)
        .where(ScanSession.project_id == project_id)
        .order_by(ScanSession.started_at.desc())
    ).all()
    if not scans:
        raise HTTPException(
            409, "A second scan is required before comparison is available"
        )
    by_id = {s.id: s for s in scans}
    current = (
        by_id.get(current_scan_id)
        if current_scan_id
        else next((s for s in scans if s.status != "failed"), None)
    )
    if current_scan_id and current is None:
        raise HTTPException(422, "Current scan must belong to this project")
    if current is None:
        raise HTTPException(409, "No usable current scan is available")
    baseline = (
        by_id.get(baseline_scan_id)
        if baseline_scan_id
        else next(
            (
                s
                for s in scans
                if s.id != current.id
                and s.started_at < current.started_at
                and s.status != "failed"
            ),
            None,
        )
    )
    if baseline_scan_id and baseline is None:
        raise HTTPException(422, "Baseline scan must belong to this project")
    if baseline is None:
        raise HTTPException(
            409, "A second scan is required before comparison is available"
        )
    if baseline.id == current.id or baseline.started_at >= current.started_at:
        raise HTTPException(
            422, "Baseline must be an earlier scan from the same project"
        )

    old_rows = db.scalars(
        select(BugFinding).where(BugFinding.scan_id == baseline.id)
    ).all()
    new_rows = db.scalars(
        select(BugFinding).where(BugFinding.scan_id == current.id)
    ).all()
    old_files = {
        f.path: f
        for f in db.scalars(
            select(ScanFile).where(ScanFile.scan_id == baseline.id)
        ).all()
    }
    new_files = {
        f.path: f
        for f in db.scalars(
            select(ScanFile).where(ScanFile.scan_id == current.id)
        ).all()
    }
    old_config, new_config = _analysis_config(baseline), _analysis_config(current)
    configs_equal = bool(
        old_config is not None and new_config is not None and old_config == new_config
    )
    groups_old, groups_new = {}, {}
    for item in old_rows:
        groups_old.setdefault(_finding_key(item), []).append(item)
    for item in new_rows:
        groups_new.setdefault(_finding_key(item), []).append(item)
    entries = []

    def make_entry(state_value, earlier, present, reason, allow_triage=True):
        selected = present or earlier
        return {
            "id": selected.id,
            "state": state_value,
            "severity": selected.severity,
            "rule_id": selected.rule_id,
            "title": selected.title,
            "path": selected.path,
            "symbol": selected.enclosing,
            "baseline": None
            if earlier is None
            else {
                "finding_id": earlier.id,
                "path": earlier.path,
                "line": earlier.line,
                "end_line": earlier.end_line,
                "evidence": earlier.evidence,
            },
            "current": None
            if present is None
            else {
                "finding_id": present.id,
                "path": present.path,
                "line": present.line,
                "end_line": present.end_line,
                "evidence": present.evidence,
            },
            "explanation": reason,
            "triage": _triage_payload(db, present or earlier) if allow_triage else None,
        }

    all_keys = set(groups_old) | set(groups_new)
    for key in sorted(all_keys, key=lambda k: (k[0], k[2] or "", k[1])):
        before, after = groups_old.get(key, []), groups_new.get(key, [])
        if before and after and len(before) == len(after) == 1:
            a, b = before[0], after[0]
            config_note = (
                " Analyzer configuration differs, but this exact stored fingerprint still matches directly."
                if old_config is not None
                and new_config is not None
                and not configs_equal
                else ""
            )
            entries.append(
                make_entry(
                    "still_present",
                    a,
                    b,
                    "The versioned BugDNA fingerprint, file and enclosing symbol match one-to-one. Line numbers may move without changing the match."
                    + config_note,
                )
            )
            continue
        if before and after:
            for item in before:
                entries.append(
                    make_entry(
                        "needs_review",
                        item,
                        None,
                        "Multiple identical occurrences make the historical pairing ambiguous; no occurrence was merged.",
                        allow_triage=False,
                    )
                )
            for item in after:
                entries.append(
                    make_entry(
                        "needs_review",
                        None,
                        item,
                        "Multiple identical occurrences make the historical pairing ambiguous; no occurrence was merged.",
                        allow_triage=False,
                    )
                )
            continue
        if before:
            for item in before:
                covered, reason = _coverage(current, item, new_files, new_config)
                if (
                    old_config is not None
                    and new_config is not None
                    and not configs_equal
                ):
                    covered, reason = (
                        False,
                        "Analyzer configuration or version differs between scans; absence cannot safely prove resolution.",
                    )
                entries.append(
                    make_entry(
                        "resolved" if covered else "needs_review",
                        item,
                        None,
                        ("No matching occurrence was found. " if covered else "")
                        + reason,
                    )
                )
        else:
            for item in after:
                covered, reason = _coverage(baseline, item, old_files, old_config)
                if (
                    old_config is not None
                    and new_config is not None
                    and not configs_equal
                ):
                    covered, reason = (
                        False,
                        "Analyzer configuration or version differs between scans; the baseline cannot safely establish novelty.",
                    )
                entries.append(
                    make_entry(
                        "new" if covered else "needs_review",
                        None,
                        item,
                        ("No earlier occurrence was found. " if covered else "")
                        + reason,
                    )
                )

    counts = Counter(entry["state"] for entry in entries)
    if state and state not in COMPARISON_STATES:
        raise HTTPException(422, "Invalid comparison state")
    if severity and severity.lower() not in {
        "critical",
        "high",
        "medium",
        "low",
        "informational",
    }:
        raise HTTPException(422, "Invalid severity")
    filtered = entries
    if state:
        filtered = [entry for entry in filtered if entry["state"] == state]
    if severity:
        filtered = [
            entry for entry in filtered if entry["severity"] == severity.lower()
        ]
    if path:
        term = path.casefold()
        filtered = [entry for entry in filtered if term in entry["path"].casefold()]
    severity_rank = {
        "critical": 0,
        "high": 1,
        "medium": 2,
        "low": 3,
        "informational": 4,
    }
    state_rank = {"new": 0, "still_present": 1, "needs_review": 2, "resolved": 3}
    filtered.sort(
        key=lambda e: (
            state_rank[e["state"]],
            severity_rank[e["severity"]],
            e["path"],
            (e["symbol"] or ""),
            (e["current"] or e["baseline"] or {}).get("line", 0),
        )
    )
    return {
        "project_id": project_id,
        "baseline": {
            "id": baseline.id,
            "started_at": baseline.started_at,
            "revision": baseline.snapshot_revision,
            "status": baseline.status,
        },
        "current": {
            "id": current.id,
            "started_at": current.started_at,
            "revision": current.snapshot_revision,
            "status": current.status,
        },
        "summary": {
            state_name: counts.get(state_name, 0)
            for state_name in sorted(COMPARISON_STATES)
        },
        "total": len(filtered),
        "offset": offset,
        "limit": limit,
        "results": filtered[offset : offset + limit],
    }


class TriageUpdate(BaseModel):
    status: str = Field(pattern=r"^(open|investigating|accepted_risk|false_positive)$")
    note: str | None = Field(default=None, max_length=2000)


def _owned_unambiguous_finding(finding_id: str, user: User, db: Session):
    finding = db.get(BugFinding, finding_id)
    if finding is None:
        raise HTTPException(404, "Finding unavailable")
    get_owned_project(db, finding.scan.project_id, user.id)
    if not finding.fingerprint_id or finding.lifecycle == "ambiguous":
        raise HTTPException(409, "Triage is unavailable for ambiguous occurrences")
    duplicates = db.scalar(
        select(BugFinding.id)
        .where(
            BugFinding.scan_id == finding.scan_id,
            BugFinding.exact_fingerprint == finding.exact_fingerprint,
            BugFinding.path == finding.path,
            BugFinding.id != finding.id,
        )
        .limit(1)
    )
    if duplicates:
        raise HTTPException(
            409,
            "Triage is unavailable for duplicate occurrences with ambiguous identity",
        )
    return finding


def _triage_response(db: Session, finding: BugFinding):
    row = db.scalar(
        select(FindingTriage).where(
            FindingTriage.fingerprint_id == finding.fingerprint_id
        )
    )
    return {
        "finding_id": finding.id,
        "status": row.status if row else "open",
        "note": row.note if row else None,
        "actor_id": row.actor_id if row else None,
        "updated_at": row.updated_at if row else None,
    }


@router.get("/findings/{finding_id}/triage")
def get_finding_triage(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    finding = _owned_unambiguous_finding(finding_id, user, db)
    result = _triage_response(db, finding)
    result["history"] = triage_history_data(db, finding)
    return result


def triage_history_data(db: Session, finding: BugFinding):
    rows = db.scalars(
        select(FindingTriageHistory)
        .where(FindingTriageHistory.fingerprint_id == finding.fingerprint_id)
        .order_by(FindingTriageHistory.created_at.desc())
    ).all()
    return [
        {
            "previous_status": r.previous_status,
            "status": r.status,
            "note": r.note,
            "actor_id": r.actor_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.patch("/findings/{finding_id}/triage")
def update_finding_triage(
    finding_id: str,
    body: TriageUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    finding = _owned_unambiguous_finding(finding_id, user, db)
    row = db.scalar(
        select(FindingTriage).where(
            FindingTriage.fingerprint_id == finding.fingerprint_id
        )
    )
    previous = row.status if row else None
    if row is None:
        row = FindingTriage(
            project_id=finding.scan.project_id,
            fingerprint_id=finding.fingerprint_id,
            status=body.status,
            note=body.note,
            actor_id=user.id,
            updated_at=datetime.now(UTC),
        )
        db.add(row)
    else:
        row.status, row.note, row.actor_id, row.updated_at = (
            body.status,
            body.note,
            user.id,
            datetime.now(UTC),
        )
    db.add(
        FindingTriageHistory(
            project_id=finding.scan.project_id,
            fingerprint_id=finding.fingerprint_id,
            previous_status=previous,
            status=body.status,
            note=body.note,
            actor_id=user.id,
            created_at=datetime.now(UTC),
        )
    )
    db.commit()
    return {
        **_triage_response(db, finding),
        "history": triage_history_data(db, finding),
    }


@router.get("/scans/{scan_id}", response_model=ScanSessionResponse)
def get_scan(
    scan_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = db.get(ScanSession, scan_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    get_owned_project(db, s.project_id, user.id)
    return ScanSessionResponse(
        id=s.id,
        project_id=s.project_id,
        scanner_version=s.scanner_version,
        status=s.status,
        complete=s.complete,
        started_at=s.started_at,
        completed_at=s.completed_at,
        duration_seconds=s.duration_seconds,
        snapshot_revision=s.snapshot_revision,
        summary=json.loads(s.summary_json),
        history_summary=json.loads(s.history_summary_json),
    )


@router.get("/scans/{scan_id}/findings", response_model=list[PersistentFindingResponse])
def list_scan_findings(
    scan_id: str,
    severity: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = db.get(ScanSession, scan_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    get_owned_project(db, s.project_id, user.id)
    stmt = select(BugFinding).where(BugFinding.scan_id == scan_id)
    if severity:
        stmt = stmt.where(BugFinding.severity == severity.lower())
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            BugFinding.title.ilike(like)
            | BugFinding.path.ilike(like)
            | BugFinding.rule_id.ilike(like)
        )
    rows = db.scalars(
        stmt.order_by(BugFinding.path, BugFinding.line, BugFinding.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [
        PersistentFindingResponse(
            id=f.id,
            scan_id=f.scan_id,
            rule_id=f.rule_id,
            title=f.title,
            description=f.description,
            category=f.category,
            severity=f.severity,
            confidence=f.confidence,
            path=f.path,
            line=f.line,
            end_line=f.end_line,
            column=f.column,
            end_column=f.end_column,
            enclosing=f.enclosing,
            evidence=f.evidence,
            recommendation=f.recommendation,
            exact_fingerprint=f.exact_fingerprint,
            similarity_group=f.similarity_group,
            lifecycle=f.lifecycle,
            historical_occurrences=f.historical_occurrences,
        )
        for f in rows
    ]


@router.get("/projects/{project_id}/dependencies")
def get_project_dependencies(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_project(db, project_id, user.id)
    latest_scan = db.scalar(
        select(ScanSession)
        .where(ScanSession.project_id == project_id)
        .order_by(ScanSession.started_at.desc())
    )
    if latest_scan is None or latest_scan.dependency_graph is None:
        raise HTTPException(status_code=404, detail="No dependency graph available")
    return json.loads(latest_scan.dependency_graph.graph_json)


def owned_finding(finding_id: str, user: User, db: Session) -> BugFinding:
    finding = db.get(BugFinding, finding_id)
    if finding is None:
        raise HTTPException(404, "Finding unavailable")
    get_owned_project(db, finding.scan.project_id, user.id)
    return finding


@router.get("/findings/{finding_id}", response_model=PersistentFindingResponse)
def get_saved_finding(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return owned_finding(finding_id, user, db)


@router.post("/findings/{finding_id}/explain")
def explain_saved_finding(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned_finding(finding_id, user, db)
    report = db.scalar(
        select(RootCauseReport).where(RootCauseReport.finding_id == finding_id)
    )
    if report is None:
        raise HTTPException(404, "Explanation unavailable for this older scan")
    return json.loads(report.report_json)
