"""Phone verification and discoverable WebAuthn credentials."""

import sqlalchemy as sa
from alembic import op

revision = "0005_login_methods"
down_revision = "0004_pwa"


def _trigger(condition):
    op.execute(
        f"""  -- internal trigger predicate
    CREATE OR REPLACE FUNCTION revoke_worker_login() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      DELETE FROM login_codes WHERE worker_id=NEW.id;
      DELETE FROM login_identities WHERE ({condition})
        AND account_id IN (SELECT id FROM accounts WHERE worker_id=NEW.id);
      RETURN NEW;
    END; $$"""  # noqa: S608
    )


def upgrade():
    op.add_column("login_codes", sa.Column("method", sa.String(30), nullable=False, server_default="telegram"))
    op.create_table(
        "outgoing_calls",
        sa.Column("phone_digest", sa.String(64), primary_key=True),
        sa.Column("challenge", sa.String(64), nullable=False, unique=True),
        sa.Column("issued", sa.BigInteger, nullable=False),
        sa.Column("reference", sa.String(128)),
    )
    op.create_table(
        "passkeys",
        sa.Column("credential", sa.String(1400), primary_key=True),
        sa.Column("identity_id", sa.Integer, sa.ForeignKey("login_identities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("public_key", sa.Text, nullable=False),
        sa.Column("counter", sa.BigInteger, nullable=False),
    )
    op.create_table(
        "passkey_challenges",
        sa.Column("challenge", sa.String(64), primary_key=True),
        sa.Column("session_digest", sa.String(64)),
        sa.Column("expires", sa.BigInteger, nullable=False),
    )
    _trigger(
        "provider='telegram' OR OLD.phone IS DISTINCT FROM NEW.phone OR OLD.is_active IS DISTINCT FROM NEW.is_active"
    )


def downgrade():
    _trigger("provider='telegram'")
    op.drop_table("passkey_challenges")
    op.drop_table("passkeys")
    op.execute("DELETE FROM login_identities WHERE provider IN ('flash_call','call_check','passkey')")
    op.execute("DELETE FROM login_codes WHERE method <> 'telegram'")
    op.drop_table("outgoing_calls")
    op.drop_column("login_codes", "method")
