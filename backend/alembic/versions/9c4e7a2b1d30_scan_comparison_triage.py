"""Persist scan analysis metadata and developer triage history."""

from alembic import op
import sqlalchemy as sa


revision = "9c4e7a2b1d30"
down_revision = "b73014e529a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("scan_sessions")}
    if "analysis_config_json" not in existing_columns:
        op.add_column("scan_sessions", sa.Column("analysis_config_json", sa.Text(), nullable=True))

    tables = {
        "finding_triage": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("fingerprint_id", sa.String(36), sa.ForeignKey("bug_fingerprints.id", ondelete="CASCADE"), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("fingerprint_id", name="uq_triage_fingerprint"),
        ),
        "finding_triage_history": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("fingerprint_id", sa.String(36), sa.ForeignKey("bug_fingerprints.id", ondelete="CASCADE"), nullable=False),
            sa.Column("previous_status", sa.String(32), nullable=True),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        ),
    }
    for name, columns in tables.items():
        if not sa.inspect(bind).has_table(name):
            op.create_table(name, *columns)
        existing_indexes = {index["name"] for index in sa.inspect(bind).get_indexes(name)}
        for suffix, column in (("project_id", "project_id"), ("fingerprint_id", "fingerprint_id")):
            index_name = f"ix_{name}_{suffix}"
            if index_name not in existing_indexes:
                op.create_index(index_name, name, [column])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for name in ("finding_triage_history", "finding_triage"):
        if inspector.has_table(name):
            op.drop_table(name)
    if "analysis_config_json" in {column["name"] for column in inspector.get_columns("scan_sessions")}:
        op.drop_column("scan_sessions", "analysis_config_json")
