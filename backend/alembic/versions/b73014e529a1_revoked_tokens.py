"""Track signed-out sessions until token expiry."""
from alembic import op
import sqlalchemy as sa

revision = "b73014e529a1"
down_revision = "dafe96e3a1d2"
branch_labels = None
depends_on = None


def upgrade():
    # Local development historically used SQLAlchemy create_all before Alembic;
    # that may have created this table while the version row still points here.
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("revoked_tokens"):
        op.create_table(
            "revoked_tokens",
            sa.Column("digest", sa.String(64), primary_key=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        )
    if not any(index["name"] == "ix_revoked_tokens_expires_at" for index in inspector.get_indexes("revoked_tokens")):
        op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"])


def downgrade():
    op.drop_table("revoked_tokens")
