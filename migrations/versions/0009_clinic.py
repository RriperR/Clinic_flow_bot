"""Shared cabinet directory and relational integrity for existing data."""

from alembic import op
import sqlalchemy as sa

revision = "0009_clinic"
down_revision = "0008_sterilization_rooms"

LINKS = (
    ("shifts", "assistant_id", "workers"),
    ("instruments", "cabinet_id", "cabinets"),
    ("instrument_moves", "instrument_id", "instruments"),
    ("instrument_moves", "from_cabinet_id", "cabinets"),
    ("instrument_moves", "to_cabinet_id", "cabinets"),
    ("knowledge_items", "manipulation_id", "knowledge_manipulations"),
    ("knowledge_manipulations", "section_id", "knowledge_sections"),
)


def upgrade():
    for table, field, target in LINKS:
        op.create_foreign_key(f"fk_{table}_{field}", table, target, [field], ["id"])
    op.add_column("instrument_moves", sa.Column("worker_id", sa.BigInteger(), sa.ForeignKey("workers.id")))
    op.execute("UPDATE instrument_moves m SET worker_id=p.worker_id FROM move_photos p WHERE p.move_id=m.id")
    op.add_column(
        "cabinets",
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False, server_default="1"),
    )
    op.execute("UPDATE cabinets c SET branch_id=r.branch_id FROM sterilization_rooms r WHERE r.cabinet_id=c.id")
    op.drop_column("sterilization_rooms", "branch_id")
    op.create_unique_constraint("uq_cabinet_branch", "cabinets", ["id", "branch_id"])
    op.create_table(
        "cabinet_aliases",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("cabinet_id", sa.BigInteger(), sa.ForeignKey("cabinets.id"), nullable=False),
    )
    op.drop_constraint("shifts_cabinet_id_fkey", "shifts", type_="foreignkey")
    op.alter_column("shifts", "branch_id", nullable=True, server_default=None)
    op.execute("""
    DO $$
    DECLARE
      other integer;
      main_room bigint;
      other_room bigint;
      room bigint;
      b integer;
      code text;
    BEGIN
      SELECT id INTO other FROM branches WHERE name='Второй филиал';
      IF other IS NULL THEN
        INSERT INTO branches(name) VALUES ('Второй филиал') RETURNING id INTO other;
      END IF;
      IF to_regclass('public.clinic_0009_secondary_rooms') IS NOT NULL THEN
        UPDATE cabinets SET branch_id=other WHERE id IN (SELECT id FROM clinic_0009_secondary_rooms);
        SELECT id INTO STRICT other_room FROM clinic_0009_secondary_rooms WHERE sterilization;
        INSERT INTO sterilization_rooms VALUES (other_room) ON CONFLICT DO NOTHING;
        DROP TABLE clinic_0009_secondary_rooms;
      END IF;
      SELECT c.id INTO main_room FROM cabinets c JOIN sterilization_rooms r ON c.id=r.cabinet_id
        WHERE c.branch_id=1 AND lower(trim(c.name))='стерилизационная';
      IF other_room IS NULL THEN
        INSERT INTO cabinets(name,branch_id,is_active) VALUES ('Стерилизационная (второй филиал)',other,true)
          RETURNING id INTO other_room;
        INSERT INTO sterilization_rooms VALUES (other_room);
      END IF;
      INSERT INTO sterilization_aliases(key,label,cabinet_id)
        SELECT lower(code_label),code_label,room_id FROM
        (VALUES ('Ст.1',main_room),('Ст.2',main_room),('Ст(Г)',other_room)) labels(code_label,room_id)
        WHERE room_id IS NOT NULL ON CONFLICT DO NOTHING;
      FOREACH code IN ARRAY ARRAY['1','2.1','2.2','3','4','5','6','7','8','1(Г)','2(Г)','3(Г)','4(Г)','5(Г)','7(Г)'] LOOP
        b := CASE WHEN right(code,3)='(Г)' THEN other ELSE 1 END;
        SELECT c.id INTO room FROM cabinets c WHERE c.branch_id=b AND c.name='Кабинет '||replace(code,'(Г)','')
          AND NOT EXISTS (SELECT FROM sterilization_rooms WHERE cabinet_id=c.id);
        IF room IS NULL THEN
          INSERT INTO cabinets(name,branch_id,is_active) VALUES ('Кабинет '||replace(code,'(Г)',''),b,true) RETURNING id INTO room;
        END IF;
        INSERT INTO cabinet_aliases VALUES (lower(code),room);
      END LOOP;
      UPDATE shifts s SET branch_id=CASE WHEN right(trim(cabinet),3)='(Г)' THEN other
        WHEN nullif(trim(cabinet),'') IS NOT NULL THEN 1 END
        WHERE cabinet_id IS NULL AND NOT EXISTS (SELECT FROM shift_plans p WHERE p.shift_id=s.id);
      UPDATE shifts s SET cabinet_id=a.cabinet_id,branch_id=c.branch_id
        FROM cabinet_aliases a JOIN cabinets c ON c.id=a.cabinet_id
        WHERE s.cabinet_id IS NULL AND lower(trim(s.cabinet))=a.key AND s.doctor_name IS DISTINCT FROM 'Стерилизационная';
      UPDATE shifts s SET cabinet_id=a.cabinet_id,branch_id=c.branch_id
        FROM sterilization_aliases a JOIN cabinets c ON c.id=a.cabinet_id
        WHERE s.cabinet_id IS NULL AND lower(trim(s.cabinet))=a.key AND s.doctor_name='Стерилизационная'
        AND a.key IN ('ст.1','ст.2','ст(г)') AND c.branch_id=s.branch_id;
    END $$""")
    op.create_foreign_key(
        "fk_shift_room_branch", "shifts", "cabinets", ["cabinet_id", "branch_id"], ["id", "branch_id"]
    )
    op.create_check_constraint("ck_room_branch", "shifts", "cabinet_id IS NULL OR branch_id IS NOT NULL")
    op.create_index("ix_shift_date_slot", "shifts", ["date", "type"])


def downgrade():
    op.drop_index("ix_shift_date_slot", table_name="shifts")
    op.drop_constraint("ck_room_branch", "shifts")
    op.drop_constraint("fk_shift_room_branch", "shifts")
    op.execute("UPDATE shifts SET cabinet_id=NULL WHERE cabinet_id NOT IN (SELECT cabinet_id FROM sterilization_rooms)")
    op.execute("UPDATE shifts SET branch_id=1 WHERE branch_id IS NULL")
    op.alter_column("shifts", "branch_id", nullable=False, server_default="1")
    op.create_foreign_key("shifts_cabinet_id_fkey", "shifts", "sterilization_rooms", ["cabinet_id"], ["cabinet_id"])
    # Older schemas cannot distinguish identically named rooms in the two branches.
    op.execute("""CREATE TABLE clinic_0009_secondary_rooms (
        id bigint PRIMARY KEY REFERENCES cabinets(id) ON DELETE CASCADE, sterilization boolean NOT NULL
    )""")
    op.execute("""INSERT INTO clinic_0009_secondary_rooms
        SELECT id, id = (SELECT cabinet_id FROM sterilization_aliases WHERE key='ст(г)')
        FROM cabinets WHERE branch_id=(SELECT branch_id FROM cabinets
          WHERE id=(SELECT cabinet_id FROM sterilization_aliases WHERE key='ст(г)'))""")
    op.drop_table("cabinet_aliases")
    op.add_column(
        "sterilization_rooms",
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False, server_default="1"),
    )
    op.execute("UPDATE sterilization_rooms r SET branch_id=c.branch_id FROM cabinets c WHERE c.id=r.cabinet_id")
    op.drop_constraint("uq_cabinet_branch", "cabinets")
    op.drop_column("cabinets", "branch_id")
    op.drop_column("instrument_moves", "worker_id")
    for table, field, _ in LINKS:
        op.drop_constraint(f"fk_{table}_{field}", table)
