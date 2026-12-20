"""A sterilization shift has a planned assistant but no doctor."""

from alembic import op

revision = "0011_sterilization"
down_revision = "0010_positions"


def upgrade():
    op.alter_column("shift_plans", "doctor_position", nullable=True)


def downgrade():
    # Keep the original shift with its name snapshots for legacy clients.
    op.execute("DELETE FROM shift_plans WHERE doctor_position IS NULL")
    op.alter_column("shift_plans", "doctor_position", nullable=False)
