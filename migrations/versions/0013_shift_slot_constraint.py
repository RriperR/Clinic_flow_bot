"""Align legacy shift indexes with the constraint created by the baseline."""

import sqlalchemy as sa
from alembic import op

revision = "0013_shift_slot_constraint"
down_revision = "0012_operations"

NAME = "uq_shift_assistant_slot"
COLUMNS = ["assistant_id", "date", "type"]


def upgrade():
    # 0001 creates a constraint on new databases. Stamped installations may
    # instead have the standalone unique index created by 0003.
    inspector = sa.inspect(op.get_bind())
    for constraint in inspector.get_unique_constraints("shifts"):
        if constraint["name"] == NAME:
            if constraint["column_names"] != COLUMNS:
                raise RuntimeError("Unexpected columns in uq_shift_assistant_slot")
            return
    for index in inspector.get_indexes("shifts"):
        if index["name"] == NAME:
            if not index["unique"] or index["column_names"] != COLUMNS:
                raise RuntimeError("Unexpected legacy index uq_shift_assistant_slot")
            op.execute(
                "ALTER TABLE shifts ADD CONSTRAINT uq_shift_assistant_slot "
                "UNIQUE USING INDEX uq_shift_assistant_slot"
            )
            return
    op.create_unique_constraint(NAME, "shifts", COLUMNS)


def downgrade():
    # Both schemas are valid at 0012. Keep the baseline constraint and its index.
    pass
