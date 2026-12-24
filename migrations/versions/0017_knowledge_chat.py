"""Private assistant conversations, anonymous knowledge gaps and PDF search."""

import sqlalchemy as sa
from alembic import op

revision = "0017_knowledge_chat"
down_revision = "0016_worker_avatar"


def upgrade():
    op.add_column("article_files", sa.Column("pdf_text", sa.Text()))
    op.create_table(
        "assistant_turns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("worker_id", sa.BigInteger(), sa.ForeignKey("workers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
    )
    op.create_index("ix_assistant_worker_turn", "assistant_turns", ["worker_id", "id"])
    op.create_table(
        "knowledge_gaps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False, unique=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("knowledge_gaps")
    op.drop_table("assistant_turns")
    op.drop_column("article_files", "pdf_text")
