"""Identify sessions by device and bind new WebAuthn sessions to their credential."""

import sqlalchemy as sa
from alembic import op

revision = "0019_session_devices"
down_revision = "0018_quiz_archive"


def upgrade():
    op.add_column("accounts", sa.Column("key_offer_seen", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("passkeys", sa.Column("label", sa.String(100)))
    op.add_column("web_sessions", sa.Column("device", sa.String(100)))
    op.add_column(
        "web_sessions",
        sa.Column("passkey_id", sa.String(1400), sa.ForeignKey("passkeys.credential", ondelete="CASCADE")),
    )


def downgrade():
    op.drop_column("web_sessions", "passkey_id")
    op.drop_column("web_sessions", "device")
    op.drop_column("passkeys", "label")
    op.drop_column("accounts", "key_offer_seen")
