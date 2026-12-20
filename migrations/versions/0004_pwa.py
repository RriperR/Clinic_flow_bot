"""First PWA release on top of the deployed Telegram schema."""

import sqlalchemy as sa
from alembic import op

revision = "0004_pwa"
down_revision = "0003_shift_unique_index"

NAME = "uq_shift_assistant_slot"
COLUMNS = ["assistant_id", "date", "type"]


def _ensure_shift_constraint():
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
                "ALTER TABLE shifts ADD CONSTRAINT uq_shift_assistant_slot UNIQUE USING INDEX uq_shift_assistant_slot"
            )
            return
    op.create_unique_constraint(NAME, "shifts", COLUMNS)


def _accounts():
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "worker_id", sa.BigInteger, sa.ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, unique=True
        ),
        sa.Column("blocked", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "login_identities",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("subject", sa.String(64), nullable=False),
        sa.Column("phone", sa.String(16), nullable=False),
        sa.UniqueConstraint("provider", "subject"),
        sa.UniqueConstraint("account_id", "provider"),
    )
    op.create_table(
        "login_codes",
        sa.Column(
            "worker_id",
            sa.BigInteger,
            sa.ForeignKey("workers.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("challenge", sa.String(64), nullable=False, unique=True),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("issued", sa.BigInteger, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
    )
    op.create_table(
        "web_sessions",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("identity_id", sa.Integer, sa.ForeignKey("login_identities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires", sa.BigInteger, nullable=False),
    )
    # Revoke even if the sheet later restores the previous values.
    op.execute("""
    CREATE FUNCTION revoke_worker_login() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      DELETE FROM login_codes WHERE worker_id=NEW.id;
      DELETE FROM login_identities WHERE provider='telegram'
        AND account_id IN (SELECT id FROM accounts WHERE worker_id=NEW.id);
      RETURN NEW;
    END; $$""")
    op.execute("""
    CREATE TRIGGER revoke_worker_login AFTER UPDATE ON workers FOR EACH ROW
    WHEN (OLD.chat_id IS DISTINCT FROM NEW.chat_id OR OLD.phone IS DISTINCT FROM NEW.phone
          OR OLD.is_active IS DISTINCT FROM NEW.is_active)
    EXECUTE FUNCTION revoke_worker_login()""")


def _staff():
    branches = op.create_table(
        "branches",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
    )
    op.bulk_insert(branches, [{"name": "Основной филиал"}])
    op.create_table(
        "worker_roles",
        sa.Column("worker_id", sa.BigInteger, sa.ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("branch_id", sa.Integer, sa.ForeignKey("branches.id"), primary_key=True),
        sa.Column("role", sa.String(32), primary_key=True),
    )
    op.create_table(
        "appointments",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("worker_id", sa.BigInteger, sa.ForeignKey("workers.id"), nullable=False),
        sa.Column("branch_id", sa.Integer, sa.ForeignKey("branches.id"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("speciality", sa.String(255), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "sheet_aliases",
        sa.Column("appointment_id", sa.BigInteger, sa.ForeignKey("appointments.id"), primary_key=True),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("key", sa.Text, nullable=False, unique=True),
    )


def _schedule():
    op.add_column("shifts", sa.Column("from_schedule", sa.Boolean, nullable=False, server_default=sa.false()))
    # Legacy imports always supplied both strings, even if blank. Admin slots omit them.
    op.execute("""
        UPDATE shifts SET from_schedule = TRUE
        WHERE id > 0 AND manual IS FALSE AND speciality IS NOT NULL AND cabinet IS NOT NULL
          AND date >= CURRENT_DATE
    """)
    op.add_column(
        "shifts",
        sa.Column("branch_id", sa.Integer, sa.ForeignKey("branches.id"), nullable=False, server_default=sa.text("1")),
    )
    op.create_table(
        "shift_plans",
        sa.Column("shift_id", sa.BigInteger, sa.ForeignKey("shifts.id", ondelete="CASCADE"), primary_key=True),
        # Sterilization shifts do not have a doctor.
        sa.Column("doctor_position", sa.BigInteger, sa.ForeignKey("appointments.id")),
        sa.Column("assistant_position", sa.BigInteger, sa.ForeignKey("appointments.id")),
    )
    op.create_table(
        "schedule_issues",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
    )


def _attachments():
    op.create_table(
        "article_files",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "article_id", sa.BigInteger, sa.ForeignKey("knowledge_manipulations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(64), nullable=False),
    )
    op.create_table(
        "move_photos",
        sa.Column("move_id", sa.BigInteger, sa.ForeignKey("instrument_moves.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("worker_id", sa.BigInteger, sa.ForeignKey("workers.id"), nullable=False),
        sa.Column("before_key", sa.String(32), nullable=False),
        sa.Column("after_key", sa.String(32), nullable=False),
    )


def _quizzes():
    op.create_table(
        "quizzes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("questions", sa.JSON, nullable=False),
        sa.Column("creator_id", sa.BigInteger, sa.ForeignKey("workers.id"), nullable=False),
    )
    op.create_table(
        "quiz_attempts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("quiz_id", sa.Integer, sa.ForeignKey("quizzes.id"), nullable=False),
        sa.Column("worker_id", sa.BigInteger, sa.ForeignKey("workers.id"), nullable=False, index=True),
        sa.Column("answers", sa.JSON, nullable=False),
        sa.Column("score", sa.Integer),
        sa.Column("version", sa.Integer, nullable=False),
        sa.UniqueConstraint("quiz_id", "worker_id"),
    )


def _operations():
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.BigInteger),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_id", sa.BigInteger),
        sa.Column("details", sa.JSON, nullable=False),
    )
    op.create_table(
        "login_limits",
        sa.Column("bucket", sa.String(64), primary_key=True),
        sa.Column("window", sa.BigInteger, nullable=False),
        sa.Column("requests", sa.Integer, nullable=False),
    )
    op.create_table(
        "job_states",
        sa.Column("job", sa.String(64), primary_key=True),
        sa.Column("updated", sa.BigInteger, nullable=False),
        sa.Column("ok", sa.Boolean, nullable=False),
    )


def upgrade():
    _ensure_shift_constraint()
    _accounts()
    _staff()
    _schedule()
    _attachments()
    _quizzes()
    _operations()


def downgrade():
    op.execute("DROP TRIGGER revoke_worker_login ON workers")
    op.execute("DROP FUNCTION revoke_worker_login()")
    op.drop_column("shifts", "from_schedule")
    op.drop_column("shifts", "branch_id")
    # Keep the original slot uniqueness guarantee, including its backing index.
    for table in (
        "job_states",
        "login_limits",
        "audit_events",
        "quiz_attempts",
        "quizzes",
        "move_photos",
        "article_files",
        "schedule_issues",
        "shift_plans",
        "sheet_aliases",
        "appointments",
        "worker_roles",
        "branches",
        "web_sessions",
        "login_codes",
        "login_identities",
        "accounts",
    ):
        op.drop_table(table)
