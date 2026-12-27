"""Version directory edits and persist the provenance of scheduled shifts."""

import sqlalchemy as sa
from alembic import op

revision = "0021_staff_schedule"
down_revision = "0020_photo_cleanup"


def upgrade():
    op.add_column("workers", sa.Column("staff_version", sa.Integer(), nullable=False, server_default="1"))
    # NULL means the source did not state whether an assistant was required.
    op.add_column("shifts", sa.Column("assistant_required", sa.Boolean()))
    # Preserve the exact historical classification used by the previous doctor report.
    op.execute("""
        UPDATE shifts s SET from_schedule=true
        WHERE NOT s.from_schedule AND s.id>0 AND s.legacy_doctor_id IS NOT NULL
          AND s.manual IS FALSE AND s.speciality IS NOT NULL AND s.cabinet IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM shift_plans p WHERE p.shift_id=s.id)
    """)
    op.execute("""
        UPDATE shifts SET assistant_required=false
        WHERE from_schedule AND lower(btrim(scheduled_assistant_name)) IN ('n/a','#n/a','н/д','#н/д')
    """)


def downgrade():
    # Keep corrected provenance. Clearing it would erase genuine imports.
    op.drop_column("shifts", "assistant_required")
    op.drop_column("workers", "staff_version")
