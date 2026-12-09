"""Relational ORM models for BugDNA AI persistence."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    projects: Mapped[list["Project"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint(
            "ci_review_token_hash", name="uq_projects_ci_review_token_hash"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    repo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ci_review_token_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    owner: Mapped["User"] = relationship(back_populates="projects")
    settings: Mapped["ProjectSetting | None"] = relationship(
        back_populates="project", cascade="all, delete-orphan", uselist=False
    )
    scans: Mapped[list["ScanSession"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    pull_request_reviews: Mapped[list["PullRequestReview"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    fingerprints: Mapped[list["BugFingerprint"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectSetting(Base):
    __tablename__ = "project_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    disabled_rules_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    extra_exclusions_json: Mapped[str] = mapped_column(
        Text, default="[]", nullable=False
    )
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="settings")


class ScanSession(Base):
    __tablename__ = "scan_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    scanner_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    complete: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    snapshot_revision: Mapped[str | None] = mapped_column(String(128), nullable=True)
    analysis_config_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    limits_json: Mapped[str] = mapped_column(Text, nullable=False)
    history_summary_json: Mapped[str] = mapped_column(
        Text, default="{}", nullable=False
    )

    project: Mapped["Project"] = relationship(back_populates="scans")
    files: Mapped[list["ScanFile"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    errors: Mapped[list["ScanErrorRecord"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    findings: Mapped[list["BugFinding"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    dependency_graph: Mapped["DependencyGraphRecord | None"] = relationship(
        back_populates="scan", cascade="all, delete-orphan", uselist=False
    )


class PullRequestReview(Base):
    """Durable, revision-bound summary and report for an analyzed pull request."""

    __tablename__ = "pull_request_reviews"
    __table_args__ = (
        Index("ix_pr_reviews_project_created", "project_id", "created_at"),
        UniqueConstraint(
            "project_id",
            "pull_request_number",
            "head_sha",
            "analyzer_config_hash",
            name="uq_pr_review_project_pr_head_config",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    repository: Mapped[str] = mapped_column(String(256), nullable=False)
    pull_request_number: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    base_sha: Mapped[str] = mapped_column(String(128), nullable=False)
    head_sha: Mapped[str] = mapped_column(String(128), nullable=False)
    previous_head_sha: Mapped[str | None] = mapped_column(String(128), nullable=True)
    analyzer_config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(32), nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    publication_status: Mapped[str] = mapped_column(
        String(32), default="preview", server_default="preview", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    project: Mapped["Project"] = relationship(back_populates="pull_request_reviews")


class ScanFile(Base):
    __tablename__ = "scan_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    scan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("scan_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    physical_lines: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    encoding: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)

    scan: Mapped["ScanSession"] = relationship(back_populates="files")


class ScanErrorRecord(Base):
    __tablename__ = "scan_errors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    scan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("scan_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column: Mapped[int | None] = mapped_column(Integer, nullable=True)

    scan: Mapped["ScanSession"] = relationship(back_populates="errors")


class BugFingerprint(Base):
    __tablename__ = "bug_fingerprints"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "exact_fingerprint", "path", name="uq_proj_fp_path"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    pattern_hash: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    exact_fingerprint: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    similarity_group: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    rule_id: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    project: Mapped["Project"] = relationship(back_populates="fingerprints")


class BugFinding(Base):
    __tablename__ = "bug_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    scan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("scan_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    fingerprint_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("bug_fingerprints.id", ondelete="SET NULL"),
        nullable=True,
    )
    rule_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    confidence: Mapped[str] = mapped_column(String(32), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    column: Mapped[int] = mapped_column(Integer, nullable=False)
    end_column: Mapped[int] = mapped_column(Integer, nullable=False)
    enclosing: Mapped[str | None] = mapped_column(String(256), nullable=True)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    detection_method: Mapped[str] = mapped_column(String(64), nullable=False)
    analyzer_version: Mapped[str] = mapped_column(String(64), nullable=False)
    exact_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    similarity_group: Mapped[str] = mapped_column(String(128), nullable=False)
    lifecycle: Mapped[str] = mapped_column(String(32), default="new", nullable=False)
    historical_occurrences: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )

    scan: Mapped["ScanSession"] = relationship(back_populates="findings")


class FindingTriage(Base):
    """Latest developer decision for one unambiguous project fingerprint."""

    __tablename__ = "finding_triage"
    __table_args__ = (UniqueConstraint("fingerprint_id", name="uq_triage_fingerprint"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    fingerprint_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("bug_fingerprints.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class FindingTriageHistory(Base):
    __tablename__ = "finding_triage_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    fingerprint_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("bug_fingerprints.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class RootCauseReport(Base):
    __tablename__ = "root_cause_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bug_findings.id", ondelete="CASCADE"), nullable=False
    )
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class AIAnalysisRecord(Base):
    __tablename__ = "ai_analysis_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bug_findings.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class FixSuggestionRecord(Base):
    __tablename__ = "fix_suggestions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bug_findings.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    generation_method: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    unified_diff: Mapped[str] = mapped_column(Text, nullable=False)
    base_file_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    diff_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    syntax_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class PatchHistoryRecord(Base):
    __tablename__ = "patch_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    fix_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("fix_suggestions.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class RegressionTestRecord(Base):
    __tablename__ = "regression_tests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bug_findings.id", ondelete="CASCADE"), nullable=False
    )
    fix_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    test_filename: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    test_code: Mapped[str] = mapped_column(Text, nullable=False)
    execution_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class DependencyGraphRecord(Base):
    __tablename__ = "dependency_graphs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    scan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("scan_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    graph_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    scan: Mapped["ScanSession"] = relationship(back_populates="dependency_graph")


class GitHubIntegration(Base):
    __tablename__ = "github_integrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    repo_full_name: Mapped[str] = mapped_column(String(256), nullable=False)
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    delivery_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token_digest: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class GitHubOAuthAccount(Base):
    __tablename__ = "github_oauth_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    github_username: Mapped[str] = mapped_column(String(120), nullable=False)
    github_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_user_token: Mapped[str] = mapped_column(Text, nullable=False)
    installation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class GitHubOAuthState(Base):
    __tablename__ = "github_oauth_states"

    state_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    flow_type: Mapped[str] = mapped_column(String(16), default="link", nullable=False)
    next_path: Mapped[str] = mapped_column(String(256), default="/github", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class GitHubOAuthExchangeCode(Base):
    __tablename__ = "github_oauth_exchange_codes"

    code_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    next_path: Mapped[str] = mapped_column(
        String(256), default="/dashboard", nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class GoogleOAuthAccount(Base):
    __tablename__ = "google_oauth_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    google_sub: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class BugMemory(Base):
    __tablename__ = "bug_memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    incident_title: Mapped[str] = mapped_column(String(200), nullable=False)
    original_symptom: Mapped[str] = mapped_column(Text, nullable=False)
    affected_behavior: Mapped[str] = mapped_column(Text, default="", nullable=False)
    input_example: Mapped[str] = mapped_column(Text, default="", nullable=False)
    observed_output: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_behavior: Mapped[str] = mapped_column(Text, nullable=False)
    clarification_question: Mapped[str] = mapped_column(Text, default="", nullable=False)
    clarification_answer: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_fix_ref: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    source_bad_revision: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    source_fixed_revision: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    related_paths_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    regression_test_name: Mapped[str] = mapped_column(String(200), nullable=False)
    regression_test_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verify_command: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class BugMemoryCheckRun(Base):
    __tablename__ = "bug_memory_check_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("bug_memories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    candidate_label: Mapped[str] = mapped_column(String(120), nullable=False)
    baseline_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    baseline_status: Mapped[str] = mapped_column(String(32), nullable=False)
    candidate_status: Mapped[str] = mapped_column(String(32), nullable=False)
    verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    test_name: Mapped[str] = mapped_column(String(200), nullable=False)
    expected_output: Mapped[str] = mapped_column(Text, nullable=False)
    actual_output: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class BugMemoryFixPR(Base):
    __tablename__ = "bug_memory_fix_prs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    finding_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    memory_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    target_repo: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    base_branch: Mapped[str] = mapped_column(String(128), default="main", nullable=False)
    branch_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_sha: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(48), nullable=False)
    syntax_valid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    diff_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    test_code: Mapped[str] = mapped_column(Text, default="", nullable=False)
    before_evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    after_evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reproduction_command: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    pr_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class GitHubAutoPRPolicy(Base):
    __tablename__ = "github_auto_pr_policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    repo_full_name: Mapped[str] = mapped_column(String(256), nullable=False)
    target_branches_json: Mapped[str] = mapped_column(Text, default='["main"]', nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
