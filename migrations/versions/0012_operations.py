"""Administrative audit, scheduler health and login throttling."""

import sqlalchemy as sa
from alembic import op

revision = "0012_operations"
down_revision = "0011_sterilization"


def upgrade():
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.BigInteger),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_id", sa.BigInteger),
        sa.Column("details", sa.JSON, nullable=False),
    )
    op.create_table(
        "login_limits",
        sa.Column("bucket", sa.String(64), primary_key=True),
        sa.Column("window", sa.BigInteger, nullable=False),
        sa.Column("requests", sa.Integer, nullable=False),
    )
    op.create_table(
        "job_states",
        sa.Column("job", sa.String(64), primary_key=True),
        sa.Column("updated", sa.BigInteger, nullable=False),
        sa.Column("ok", sa.Boolean, nullable=False),
    )


def downgrade():
    op.drop_table("job_states")
    op.drop_table("login_limits")
    op.drop_table("audit_events")
