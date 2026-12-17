"""Branch-scoped staff roles. Existing admins remain in admins and environment."""

import sqlalchemy as sa
from alembic import op

revision = "0005_worker_roles"
down_revision = "0004_web_auth"


def upgrade():
    branches = op.create_table(
        "branches",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
    )
    op.bulk_insert(branches, [{"name": "Основной филиал"}])
    op.create_table(
        "worker_roles",
        sa.Column("worker_id", sa.BigInteger, sa.ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("branch_id", sa.Integer, sa.ForeignKey("branches.id"), primary_key=True),
        sa.Column("role", sa.String(32), primary_key=True),
    )


def downgrade():
    op.drop_table("worker_roles")
    op.drop_table("branches")
