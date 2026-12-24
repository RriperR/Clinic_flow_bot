"""Archiving a quiz only prevents new assignments."""

import sqlalchemy as sa
from alembic import op

revision = "0018_quiz_archive"
down_revision = "0017_knowledge_chat"


def upgrade():
    op.add_column("quizzes", sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("quizzes", "archived")
