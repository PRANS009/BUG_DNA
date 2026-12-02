"""Persist revision-bound pull request review reports."""

import sqlalchemy as sa

from alembic import op

revision = "4d3e7a921a6b"
down_revision = "9c4e7a2b1d30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    project_columns = {column["name"] for column in inspector.get_columns("projects")}
    if "ci_review_token_hash" not in project_columns:
        with op.batch_alter_table("projects") as batch_op:
            batch_op.add_column(
                sa.Column("ci_review_token_hash", sa.String(length=64), nullable=True)
            )
            batch_op.create_unique_constraint(
                "uq_projects_ci_review_token_hash", ["ci_review_token_hash"]
            )

    if not inspector.has_table("pull_request_reviews"):
        op.create_table(
            "pull_request_reviews",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("repository", sa.String(length=256), nullable=False),
            sa.Column("pull_request_number", sa.Integer(), nullable=False),
            sa.Column("schema_version", sa.String(length=64), nullable=False),
            sa.Column("base_sha", sa.String(length=128), nullable=False),
            sa.Column("head_sha", sa.String(length=128), nullable=False),
            sa.Column("previous_head_sha", sa.String(length=128), nullable=True),
            sa.Column("analyzer_config_hash", sa.String(length=64), nullable=False),
            sa.Column("analysis_status", sa.String(length=32), nullable=False),
            sa.Column("summary_json", sa.Text(), nullable=False),
            sa.Column("report_json", sa.Text(), nullable=False),
            sa.Column(
                "publication_status",
                sa.String(length=32),
                server_default="preview",
                nullable=False,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "project_id",
                "pull_request_number",
                "head_sha",
                "analyzer_config_hash",
                name="uq_pr_review_project_pr_head_config",
            ),
        )

    indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("pull_request_reviews")
    }
    if "ix_pull_request_reviews_project_id" not in indexes:
        op.create_index(
            "ix_pull_request_reviews_project_id", "pull_request_reviews", ["project_id"]
        )
    if "ix_pr_reviews_project_created" not in indexes:
        op.create_index(
            "ix_pr_reviews_project_created",
            "pull_request_reviews",
            ["project_id", "created_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("pull_request_reviews"):
        indexes = {
            index["name"]
            for index in sa.inspect(bind).get_indexes("pull_request_reviews")
        }
        if "ix_pr_reviews_project_created" in indexes:
            op.drop_index(
                "ix_pr_reviews_project_created", table_name="pull_request_reviews"
            )
        if "ix_pull_request_reviews_project_id" in indexes:
            op.drop_index(
                "ix_pull_request_reviews_project_id",
                table_name="pull_request_reviews",
            )
        op.drop_table("pull_request_reviews")

    project_columns = {
        column["name"] for column in sa.inspect(bind).get_columns("projects")
    }
    if "ci_review_token_hash" in project_columns:
        with op.batch_alter_table("projects") as batch_op:
            batch_op.drop_constraint(
                "uq_projects_ci_review_token_hash", type_="unique"
            )
            batch_op.drop_column("ci_review_token_hash")
