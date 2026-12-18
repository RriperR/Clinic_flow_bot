"""Track shifts owned by the schedule importer."""

import sqlalchemy as sa
from alembic import op

revision = "0009_schedule_source"
down_revision = "0008_move_photos"


def upgrade():
    op.add_column("shifts", sa.Column("from_schedule", sa.Boolean, nullable=False, server_default=sa.false()))
    # Legacy imports always supplied both strings, even if blank. Admin slots omit them.
    op.execute("""
        UPDATE shifts SET from_schedule = TRUE
        WHERE id > 0 AND manual IS FALSE AND speciality IS NOT NULL AND cabinet IS NOT NULL
          AND date >= CURRENT_DATE
    """)


def downgrade():
    op.drop_column("shifts", "from_schedule")
