"""Identify sterilization rooms independently of names, employees and schedule labels."""

import sqlalchemy as sa
from alembic import op

revision = "0008_sterilization_rooms"
down_revision = "0007_service_cards"


def upgrade():
    op.create_table(
        "sterilization_rooms",
        sa.Column("cabinet_id", sa.BigInteger(), sa.ForeignKey("cabinets.id"), primary_key=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False),
    )
    op.create_table(
        "sterilization_aliases",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("cabinet_id", sa.BigInteger(), sa.ForeignKey("sterilization_rooms.cabinet_id"), nullable=False),
    )
    op.add_column("shifts", sa.Column("cabinet_id", sa.BigInteger(), sa.ForeignKey("sterilization_rooms.cabinet_id")))
    op.create_index("ix_shift_room_slot", "shifts", ["cabinet_id", "date", "type"])
    op.execute("""
        INSERT INTO cabinets (name, is_active)
        SELECT 'Стерилизационная', true WHERE NOT EXISTS (SELECT FROM cabinets)
    """)
    op.execute("""
        INSERT INTO sterilization_rooms (cabinet_id, branch_id)
        SELECT id, 1 FROM cabinets WHERE lower(btrim(name))='стерилизационная'
    """)
    # Old codes may represent different clinics. Never guess a historical room from a name.


def downgrade():
    op.drop_index("ix_shift_room_slot", table_name="shifts")
    op.drop_column("shifts", "cabinet_id")
    op.drop_table("sterilization_aliases")
    op.drop_table("sterilization_rooms")
