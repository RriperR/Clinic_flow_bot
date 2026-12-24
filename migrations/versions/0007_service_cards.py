"""Keep old survey participants for audit, outside the employee directory."""

import sqlalchemy as sa
from alembic import op

revision = "0007_service_cards"
down_revision = "0006_history_workers"


def upgrade():
    op.add_column("workers", sa.Column("legacy_placeholder", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""
        UPDATE workers SET legacy_placeholder = true
        WHERE lower(btrim(full_name)) IN ('стерилизационная', '-----------')
    """)
    op.execute("""
        UPDATE shifts SET legacy_doctor_id = NULL
        WHERE legacy_doctor_id IN (SELECT id FROM workers WHERE legacy_placeholder)
    """)


def downgrade():
    op.execute("""
        UPDATE shifts s SET legacy_doctor_id = w.id
        FROM (SELECT lower(btrim(full_name)) AS label, min(id) AS id
              FROM workers WHERE legacy_placeholder
              GROUP BY lower(btrim(full_name)) HAVING count(*) = 1) w
        WHERE s.legacy_doctor_id IS NULL AND lower(btrim(s.doctor_name)) = w.label
          AND NOT EXISTS (SELECT 1 FROM shift_plans p WHERE p.shift_id=s.id)
    """)
    op.drop_column("workers", "legacy_placeholder")
