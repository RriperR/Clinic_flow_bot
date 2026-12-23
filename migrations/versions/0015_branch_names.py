"""Use confirmed clinic branch names without changing historical assignments."""

from alembic import op

revision = "0015_branch_names"
down_revision = "0014_chairs"


def upgrade():
    op.execute("UPDATE branches SET name='Шамиля' WHERE id=1 AND name='Основной филиал'")
    op.execute("""
        UPDATE cabinets SET name='Стерилизационная (Гамидова)'
        WHERE name='Стерилизационная (второй филиал)'
          AND id IN (SELECT cabinet_id FROM sterilization_aliases WHERE key='ст(г)')
    """)
    op.execute("UPDATE branches SET name='Гамидова' WHERE name='Второй филиал'")


def downgrade():
    op.execute("UPDATE branches SET name='Основной филиал' WHERE id=1 AND name='Шамиля'")
    op.execute("""
        UPDATE cabinets SET name='Стерилизационная (второй филиал)'
        WHERE name='Стерилизационная (Гамидова)'
          AND id IN (SELECT cabinet_id FROM sterilization_aliases WHERE key='ст(г)')
    """)
    op.execute("UPDATE branches SET name='Второй филиал' WHERE name='Гамидова'")
