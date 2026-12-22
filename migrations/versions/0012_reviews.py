"""Preserve historical answers and match only unambiguous completed assignments."""

import sqlalchemy as sa
from alembic import op

revision = "0012_reviews"
down_revision = "0011_staff"


def upgrade():
    op.add_column("pairs", sa.Column("survey_id", sa.BigInteger(), sa.ForeignKey("surveys.id")))
    op.add_column("answers", sa.Column("pair_id", sa.BigInteger(), sa.ForeignKey("pairs.id"), unique=True))
    op.execute("""UPDATE pairs p SET survey_id=s.id FROM (
        SELECT speciality,min(id) id FROM surveys GROUP BY speciality HAVING count(*)=1
    ) s WHERE s.speciality=p.survey""")
    op.execute("""
        WITH candidates AS (
          SELECT a.id answer_id,p.id pair_id,
                 count(*) OVER (PARTITION BY a.id) assignments,
                 count(*) OVER (PARTITION BY p.id) responses
            FROM answers a JOIN pairs p ON p.status='done' AND p.date=a.survey_date
             AND p.subject_id=a.subject_id AND p.object_id=a.object_id AND p.survey=a.survey
        )
        UPDATE answers a SET pair_id=c.pair_id FROM candidates c
          WHERE a.id=c.answer_id AND c.assignments=1 AND c.responses=1
    """)
    op.execute("""SELECT setval(pg_get_serial_sequence('surveys','id'),
        greatest(pg_sequence_last_value(pg_get_serial_sequence('surveys','id')::regclass),max(id)),true)
        FROM surveys HAVING max(id)>0""")


def downgrade():
    op.drop_column("answers", "pair_id")
    op.drop_column("pairs", "survey_id")
