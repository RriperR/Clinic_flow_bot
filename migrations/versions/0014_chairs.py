"""One physical room with two independently staffed chairs."""

import sqlalchemy as sa
from alembic import op

revision = "0014_chairs"
down_revision = "0013_archive"

LINKS = (("instruments", "cabinet_id"), ("instrument_moves", "from_cabinet_id"), ("instrument_moves", "to_cabinet_id"))


def upgrade():
    for table in ("shifts", "cabinet_aliases"):
        op.add_column(table, sa.Column("chair_no", sa.Integer()))
    op.execute("""CREATE TABLE clinic_archive.chair_rooms AS
        SELECT c.*,a.key FROM cabinets c JOIN cabinet_aliases a ON a.cabinet_id=c.id
        WHERE a.key IN ('2.1','2.2')""")
    op.execute("""DO $$
    DECLARE first_room bigint; second_room bigint;
    BEGIN
      SELECT id INTO STRICT first_room FROM clinic_archive.chair_rooms WHERE key='2.1' AND branch_id=1;
      SELECT id INTO STRICT second_room FROM clinic_archive.chair_rooms WHERE key='2.2' AND branch_id=1;
      IF first_room=second_room OR EXISTS (
        SELECT FROM cabinets WHERE branch_id=1 AND name='Кабинет 2' AND id NOT IN (first_room,second_room)
      ) THEN RAISE EXCEPTION 'Review conflicting room 2 mappings'; END IF;
      UPDATE cabinets SET name='Кабинет 2' WHERE id=first_room;
      UPDATE cabinet_aliases SET cabinet_id=first_room,chair_no=CASE key WHEN '2.1' THEN 1 ELSE 2 END
        WHERE key IN ('2.1','2.2');
      UPDATE shifts SET chair_no=CASE cabinet_id WHEN first_room THEN 1 ELSE 2 END, cabinet_id=first_room
        WHERE cabinet_id IN (first_room,second_room);
      UPDATE shift_sessions SET cabinet_id=first_room WHERE cabinet_id=second_room;
    END $$""")
    for table, field in LINKS:
        op.execute(f"""CREATE TABLE clinic_archive.chair_{field} AS SELECT id FROM {table}
            WHERE {field}=(SELECT id FROM clinic_archive.chair_rooms WHERE key='2.2')""")
        op.execute(f"""UPDATE {table} SET {field}=(SELECT id FROM clinic_archive.chair_rooms WHERE key='2.1')
            WHERE id IN (SELECT id FROM clinic_archive.chair_{field})""")
    op.execute("DELETE FROM cabinets WHERE id=(SELECT id FROM clinic_archive.chair_rooms WHERE key='2.2')")
    op.execute("""
    WITH grouped AS (
        SELECT id, min(id) OVER (PARTITION BY date,type,cabinet_id,doctor_id) AS parent
        FROM shift_sessions WHERE doctor_id IS NOT NULL AND cabinet_id=(
          SELECT cabinet_id FROM cabinet_aliases WHERE key='2.1')
    ), merged AS (
        UPDATE shifts s SET session_id=g.parent FROM grouped g
        WHERE s.session_id=g.id AND g.parent<>g.id RETURNING g.id
    )
    DELETE FROM shift_sessions WHERE id IN (SELECT id FROM merged)
    """)


def downgrade():
    op.execute("""DO $$
    DECLARE second_room bigint; h record; separate bigint;
    BEGIN
      INSERT INTO cabinets(id,name,branch_id,is_active)
        SELECT id,name,branch_id,is_active FROM clinic_archive.chair_rooms WHERE key='2.2'
        RETURNING id INTO second_room;
      UPDATE cabinets c SET name=a.name FROM clinic_archive.chair_rooms a WHERE a.key='2.1' AND c.id=a.id;
      FOR h IN SELECT DISTINCT header.* FROM shift_sessions header JOIN shifts s ON s.session_id=header.id
          WHERE s.chair_no=2 AND s.cabinet_id=(SELECT cabinet_id FROM cabinet_aliases WHERE key='2.2')
      LOOP
        IF EXISTS(SELECT FROM shifts WHERE session_id=h.id AND chair_no IS DISTINCT FROM 2) THEN
          INSERT INTO shift_sessions(date,type,branch_id,cabinet_id,doctor_id)
            VALUES(h.date,h.type,h.branch_id,second_room,h.doctor_id) RETURNING id INTO separate;
        ELSE
          separate := h.id;
          UPDATE shift_sessions SET cabinet_id=second_room WHERE id=h.id;
        END IF;
        UPDATE shifts SET session_id=separate,cabinet_id=second_room WHERE session_id=h.id AND chair_no=2;
      END LOOP;
      UPDATE cabinet_aliases SET cabinet_id=second_room WHERE key='2.2';
    END $$""")
    for table, field in LINKS:
        op.execute(f"""UPDATE {table} SET {field}=(SELECT id FROM clinic_archive.chair_rooms WHERE key='2.2')
            WHERE id IN (SELECT id FROM clinic_archive.chair_{field})
            AND {field}=(SELECT id FROM clinic_archive.chair_rooms WHERE key='2.1')""")
        op.execute(f"DROP TABLE clinic_archive.chair_{field}")
    op.execute("DROP TABLE clinic_archive.chair_rooms")
    for table in ("shifts", "cabinet_aliases"):
        op.drop_column(table, "chair_no")
