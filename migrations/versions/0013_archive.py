"""Preserve original bot counters and non-person survey participants outside the live directory."""

import sqlalchemy as sa
from alembic import op

revision = "0013_archive"
down_revision = "0012_reviews"

COUNTERS = tuple(
    f"{metric}_{period}" for metric in ("shifts", "given", "replacement", "manual") for period in ("week", "month")
)
FIELDS = ", ".join(COUNTERS)


def upgrade():
    op.execute("LOCK TABLE workers, pairs, answers IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT FROM workers w WHERE w.legacy_placeholder AND (
           EXISTS(SELECT FROM accounts WHERE worker_id=w.id)
        OR EXISTS(SELECT FROM login_codes WHERE worker_id=w.id)
        OR EXISTS(SELECT FROM admins WHERE worker_id=w.id)
        OR EXISTS(SELECT FROM appointments WHERE worker_id=w.id)
      )) THEN RAISE EXCEPTION 'A service card has live access. Review before archiving'; END IF;
    END $$""")
    op.execute("CREATE SCHEMA clinic_archive")
    op.execute(f"CREATE TABLE clinic_archive.counters AS SELECT id,{FIELDS} FROM workers WHERE NOT legacy_placeholder")
    op.execute("ALTER TABLE clinic_archive.counters ADD PRIMARY KEY(id)")
    op.execute("CREATE TABLE clinic_archive.services AS SELECT * FROM workers WHERE legacy_placeholder")
    op.execute("ALTER TABLE clinic_archive.services ADD PRIMARY KEY(id)")
    for table in ("pairs", "answers"):
        op.execute(f"""CREATE TABLE clinic_archive.{table} AS
            SELECT id,subject_id,object_id FROM {table}
            WHERE subject_id IN (SELECT id FROM clinic_archive.services)
               OR object_id IN (SELECT id FROM clinic_archive.services)""")
        op.execute(f"ALTER TABLE clinic_archive.{table} ADD PRIMARY KEY(id)")
        for field in ("subject_id", "object_id"):
            op.execute(f"UPDATE {table} SET {field}=NULL WHERE {field} IN (SELECT id FROM clinic_archive.services)")
    op.execute("DELETE FROM workers WHERE id IN (SELECT id FROM clinic_archive.services)")
    op.drop_column("workers", "legacy_placeholder")
    for field in COUNTERS:
        op.drop_column("workers", field)
    # This projection lets rehearsal compare every original column in both directions.
    op.execute(f"""CREATE VIEW clinic_archive.original_workers AS
        SELECT w.id,w.full_name,w.file_id,w.chat_id,w.speciality,w.phone,w.is_active,{FIELDS}
          FROM workers w LEFT JOIN clinic_archive.counters c USING(id)
        UNION ALL SELECT id,full_name,file_id,chat_id,speciality,phone,is_active,{FIELDS}
          FROM clinic_archive.services""")


def downgrade():
    op.execute("DROP VIEW clinic_archive.original_workers")
    op.add_column("workers", sa.Column("legacy_placeholder", sa.Boolean(), nullable=False, server_default=sa.false()))
    for field in COUNTERS:
        op.add_column("workers", sa.Column(field, sa.Integer(), nullable=False, server_default="0"))
        op.alter_column("workers", field, server_default=None)
    op.execute(
        f"UPDATE workers w SET ({FIELDS})=({','.join('c.' + f for f in COUNTERS)}) FROM clinic_archive.counters c WHERE c.id=w.id"
    )
    columns = "id,full_name,file_id,chat_id,speciality,phone,is_active,legacy_placeholder," + FIELDS
    op.execute(f"INSERT INTO workers({columns}) SELECT {columns} FROM clinic_archive.services")
    for table in ("pairs", "answers"):
        op.execute(
            f"UPDATE {table} p SET subject_id=a.subject_id,object_id=a.object_id FROM clinic_archive.{table} a WHERE p.id=a.id"
        )
        op.execute(f"DROP TABLE clinic_archive.{table}")
    op.execute("DROP TABLE clinic_archive.services,clinic_archive.counters")
    op.execute("DROP SCHEMA clinic_archive")
