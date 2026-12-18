"""Store PWA instrument photos independently of Telegram."""

import sqlalchemy as sa
from alembic import op

revision = "0008_move_photos"
down_revision = "0007_quizzes"


def upgrade():
    op.create_table(
        "move_photos",
        sa.Column("move_id", sa.BigInteger, sa.ForeignKey("instrument_moves.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("worker_id", sa.BigInteger, sa.ForeignKey("workers.id"), nullable=False),
        sa.Column("before", sa.LargeBinary, nullable=False),
        sa.Column("after", sa.LargeBinary, nullable=False),
    )


def downgrade():
    op.drop_table("move_photos")
