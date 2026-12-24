"""Store the PWA avatar key separately from legacy Telegram file identifiers."""

import sqlalchemy as sa
from alembic import op

revision = "0016_worker_avatar"
down_revision = "0015_branch_names"


def upgrade():
    op.add_column("workers", sa.Column("avatar_key", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("workers", "avatar_key")
