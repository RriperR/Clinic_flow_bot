"""One source of staff roles. Bind verified administrator cards to employees."""

import sqlalchemy as sa
from alembic import op

revision = "0011_staff"
down_revision = "0010_sessions"


def upgrade():
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT worker_id,branch_id,role FROM appointments WHERE active
                 EXCEPT SELECT worker_id,branch_id,role FROM worker_roles)
        THEN RAISE EXCEPTION 'Unapproved active positions. Reconcile roles before upgrading'; END IF;
    END $$""")
    op.execute("""INSERT INTO appointments(worker_id,branch_id,role,speciality)
        SELECT worker_id,branch_id,role,'' FROM worker_roles
        EXCEPT SELECT worker_id,branch_id,role,'' FROM appointments WHERE active""")
    op.drop_table("worker_roles")
    op.add_column("admins", sa.Column("worker_id", sa.BigInteger(), sa.ForeignKey("workers.id"), unique=True))
    op.alter_column("admins", "chat_id", nullable=True)
    op.execute("""UPDATE admins a SET worker_id=w.id FROM
        (SELECT min(id) id,chat_id FROM workers WHERE is_active AND NOT legacy_placeholder
         AND nullif(trim(chat_id),'') IS NOT NULL GROUP BY chat_id HAVING count(*)=1) w
        WHERE w.chat_id=a.chat_id""")
    op.create_check_constraint("ck_admin_identity", "admins", "worker_id IS NOT NULL OR chat_id IS NOT NULL")


def downgrade():
    op.create_table(
        "worker_roles",
        sa.Column("worker_id", sa.BigInteger(), sa.ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), primary_key=True),
        sa.Column("role", sa.String(32), primary_key=True),
    )
    op.execute("INSERT INTO worker_roles SELECT DISTINCT worker_id,branch_id,role FROM appointments WHERE active")
    # Refuse a downgrade if it would silently revoke a phone-only administrator.
    op.alter_column("admins", "chat_id", nullable=False)
    op.drop_constraint("ck_admin_identity", "admins")
    op.drop_column("admins", "worker_id")
