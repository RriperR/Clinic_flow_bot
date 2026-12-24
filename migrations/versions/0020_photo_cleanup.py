"""Retain retryable deletion work after retiring expired instrument photo links."""

import sqlalchemy as sa
from alembic import op

revision = "0020_photo_cleanup"
down_revision = "0019_session_devices"


def upgrade():
    op.create_table("expired_move_files", sa.Column("key", sa.String(32), primary_key=True))


def downgrade():
    op.drop_table("expired_move_files")
