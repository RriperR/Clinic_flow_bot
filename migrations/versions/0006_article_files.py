"""Private attachments for knowledge articles."""

import sqlalchemy as sa
from alembic import op

revision = "0006_article_files"
down_revision = "0005_worker_roles"


def upgrade():
    op.create_table(
        "article_files",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("article_id", sa.BigInteger, sa.ForeignKey("knowledge_manipulations.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(64), nullable=False),
    )


def downgrade():
    op.drop_table("article_files")
