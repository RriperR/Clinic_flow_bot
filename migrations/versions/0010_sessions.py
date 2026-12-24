"""One session can contain several independent assistant assignments."""

import sqlalchemy as sa
from alembic import op

revision = "0010_sessions"
down_revision = "0009_clinic"


def upgrade():
    op.create_table(
        "shift_sessions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id")),
        sa.Column("cabinet_id", sa.BigInteger()),
        sa.Column("doctor_id", sa.BigInteger(), sa.ForeignKey("workers.id")),
        sa.ForeignKeyConstraint(["cabinet_id", "branch_id"], ["cabinets.id", "cabinets.branch_id"]),
        sa.UniqueConstraint("id", "date", "type", name="uq_session_time"),
    )
    op.add_column("shifts", sa.Column("session_id", sa.BigInteger()))
    op.execute("""
        WITH mapped AS (
          SELECT s.id, CASE WHEN r.cabinet_id IS NOT NULL AND s.doctor_name='Стерилизационная'
            THEN min(s.id) OVER (PARTITION BY s.date,s.type,s.cabinet_id,s.doctor_name)
            ELSE s.id END AS parent
          FROM shifts s LEFT JOIN sterilization_rooms r ON r.cabinet_id=s.cabinet_id
          WHERE s.date IS NOT NULL AND s.type IS NOT NULL
        )
        UPDATE shifts s SET session_id=m.parent FROM mapped m WHERE m.id=s.id
    """)
    op.execute("""
        INSERT INTO shift_sessions(id,date,type,branch_id,cabinet_id,doctor_id)
        SELECT s.id,s.date,s.type,s.branch_id,s.cabinet_id,coalesce(a.worker_id,s.legacy_doctor_id)
          FROM shifts s LEFT JOIN shift_plans p ON p.shift_id=s.id
          LEFT JOIN appointments a ON a.id=p.doctor_position WHERE s.id=s.session_id
    """)
    op.execute(
        "SELECT setval(pg_get_serial_sequence('shift_sessions','id'), greatest(1,coalesce(max(id),0)+1),false) FROM shift_sessions"
    )
    op.create_foreign_key(
        "fk_assignment_time", "shifts", "shift_sessions", ["session_id", "date", "type"], ["id", "date", "type"]
    )
    op.create_index("ix_shift_session", "shifts", ["session_id"])
    # Both clients still write the legacy table. Serialise even the first booking.
    op.execute("""
    CREATE FUNCTION link_shift_session() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.date IS NULL OR NEW.type IS NULL THEN RETURN NEW; END IF;
      IF NEW.cabinet_id IS NOT NULL THEN
        PERFORM 1 FROM cabinets WHERE id=NEW.cabinet_id FOR UPDATE;
        IF EXISTS(SELECT FROM sterilization_rooms WHERE cabinet_id=NEW.cabinet_id) THEN
          SELECT s.session_id INTO NEW.session_id FROM shifts s
            WHERE s.cabinet_id=NEW.cabinet_id AND s.date=NEW.date AND s.type=NEW.type
            AND s.session_id IS NOT NULL ORDER BY s.id LIMIT 1;
        END IF;
      END IF;
      IF NEW.session_id IS NULL THEN
        INSERT INTO shift_sessions(date,type,branch_id,cabinet_id,doctor_id)
          VALUES(NEW.date,NEW.type,NEW.branch_id,NEW.cabinet_id,NEW.legacy_doctor_id)
          RETURNING id INTO NEW.session_id;
      ELSIF NOT EXISTS(SELECT FROM shift_sessions h WHERE h.id=NEW.session_id
        AND h.cabinet_id IS NOT DISTINCT FROM NEW.cabinet_id AND h.branch_id IS NOT DISTINCT FROM NEW.branch_id
        AND h.doctor_id IS NOT DISTINCT FROM NEW.legacy_doctor_id) THEN
        RAISE EXCEPTION 'Session mismatch';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER link_session BEFORE INSERT ON shifts
        FOR EACH ROW EXECUTE FUNCTION link_shift_session()""")
    op.execute("""
    CREATE FUNCTION cleanup_shift_session() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      DELETE FROM shift_sessions WHERE id=OLD.session_id AND NOT EXISTS
        (SELECT FROM shifts WHERE session_id=OLD.session_id);
      RETURN OLD;
    END $$""")
    op.execute("""CREATE TRIGGER cleanup_session AFTER DELETE ON shifts
        FOR EACH ROW EXECUTE FUNCTION cleanup_shift_session()""")
    op.execute("""
    CREATE FUNCTION set_session_doctor() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      UPDATE shift_sessions SET doctor_id=(SELECT worker_id FROM appointments WHERE id=NEW.doctor_position)
        WHERE id=(SELECT session_id FROM shifts WHERE id=NEW.shift_id);
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER session_doctor AFTER INSERT OR UPDATE ON shift_plans
        FOR EACH ROW WHEN (NEW.doctor_position IS NOT NULL) EXECUTE FUNCTION set_session_doctor()""")


def downgrade():
    for name, table, function in (
        ("session_doctor", "shift_plans", "set_session_doctor"),
        ("link_session", "shifts", "link_shift_session"),
        ("cleanup_session", "shifts", "cleanup_shift_session"),
    ):
        op.execute(f"DROP TRIGGER {name} ON {table}")
        op.execute(f"DROP FUNCTION {function}()")
    op.drop_constraint("fk_assignment_time", "shifts")
    op.drop_column("shifts", "session_id")
    op.drop_table("shift_sessions")
