"""Branch positions and optional identity-based shift plans."""
from alembic import op

revision = "0010_positions"
down_revision = "0009_schedule_source"


def upgrade():
    op.execute("""CREATE TABLE appointments (
        id BIGSERIAL PRIMARY KEY, worker_id BIGINT NOT NULL REFERENCES workers(id),
        branch_id INTEGER NOT NULL REFERENCES branches(id), role VARCHAR(32) NOT NULL,
        speciality VARCHAR(255) NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE)""")
    op.execute("""CREATE TABLE sheet_aliases (
        appointment_id BIGINT PRIMARY KEY REFERENCES appointments(id), label TEXT NOT NULL, key TEXT UNIQUE NOT NULL)""")
    op.execute("""INSERT INTO appointments(worker_id, branch_id, role, speciality)
        SELECT worker_id, branch_id, role, CASE WHEN role='doctor' THEN COALESCE(speciality,'') ELSE '' END
        FROM worker_roles JOIN workers ON workers.id=worker_id""")
    op.execute("ALTER TABLE shifts ADD COLUMN branch_id INTEGER NOT NULL DEFAULT 1 REFERENCES branches(id)")
    op.execute("""CREATE TABLE shift_plans (
        shift_id BIGINT PRIMARY KEY REFERENCES shifts(id) ON DELETE CASCADE,
        doctor_position BIGINT NOT NULL REFERENCES appointments(id),
        assistant_position BIGINT REFERENCES appointments(id))""")
    op.execute("CREATE TABLE schedule_issues (id SERIAL PRIMARY KEY, day DATE NOT NULL, message TEXT NOT NULL)")


def downgrade():
    op.execute("DROP TABLE schedule_issues, shift_plans, sheet_aliases, appointments")
    op.execute("ALTER TABLE shifts DROP COLUMN branch_id")
