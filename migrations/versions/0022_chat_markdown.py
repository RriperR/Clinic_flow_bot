"""Keep existing conversations separate per worker and mark Markdown explicitly."""

import sqlalchemy as sa
from alembic import op

revision = "0022_chat_markdown"
down_revision = "0021_staff_schedule"


def upgrade():
    op.add_column("assistant_turns", sa.Column("chat_id", sa.String(32), nullable=False, server_default="legacy"))
    op.add_column("assistant_turns", sa.Column("unanswered", sa.Boolean(), nullable=False, server_default="false"))
    op.create_index("ix_assistant_chat_turn", "assistant_turns", ["worker_id", "chat_id", "id"])
    op.add_column("knowledge_items", sa.Column("markdown", sa.Boolean(), nullable=False, server_default="false"))


def downgrade():
    # An old client would mix independent conversations and show raw Markdown.
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS(SELECT FROM assistant_turns WHERE chat_id <> 'legacy' OR unanswered) "
        "OR EXISTS(SELECT FROM knowledge_items WHERE markdown)"
    )):
        raise RuntimeError("Restore a pre-upgrade snapshot to avoid mixing chats or losing formatting")
    op.drop_column("knowledge_items", "markdown")
    op.drop_index("ix_assistant_chat_turn", table_name="assistant_turns")
    op.drop_column("assistant_turns", "unanswered")
    op.drop_column("assistant_turns", "chat_id")
