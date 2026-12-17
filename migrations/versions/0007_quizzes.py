"""One attempt per employee per quiz."""

import sqlalchemy as sa
from alembic import op

revision = "0007_quizzes"
down_revision = "0006_article_files"


def upgrade():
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


def downgrade():
    op.drop_table("quiz_attempts")
    op.drop_table("quizzes")
