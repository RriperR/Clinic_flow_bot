"""Separate employee accounts, verified identities and web sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0004_web_auth"
down_revision = "0003_shift_unique_index"


def upgrade():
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


def downgrade():
    op.execute("DROP TRIGGER revoke_worker_login ON workers")
    op.execute("DROP FUNCTION revoke_worker_login()")
    for table in ("web_sessions", "login_codes", "login_identities", "accounts"):
        op.drop_table(table)
