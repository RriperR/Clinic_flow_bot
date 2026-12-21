"""Freeze unambiguous historical identities before staff cards can be edited."""

import sqlalchemy as sa
from alembic import op

revision = "0006_history_workers"
down_revision = "0005_login_methods"

LINKS = {
    "shifts": {"legacy_doctor_id": "doctor_name", "legacy_planned_id": "scheduled_assistant_name"},
    "pairs": {"subject_id": "subject", "object_id": "object"},
    "answers": {"subject_id": "subject", "object_id": "object"},
}


def key(value):
    return " ".join((value or "").casefold().split())


def upgrade():
    db = op.get_bind()
    db.execute(sa.text("LOCK TABLE workers, shifts, shift_plans, pairs, answers IN SHARE ROW EXCLUSIVE MODE"))
    owners = {}
    for worker_id, name in db.execute(sa.text("SELECT id, full_name FROM workers")):
        label = key(name)
        if label and not label.startswith("#"):
            owners[label] = worker_id if label not in owners else None

    for table, fields in LINKS.items():
        for column in fields:
            op.add_column(table, sa.Column(column, sa.BigInteger(), sa.ForeignKey("workers.id")))
        # Current schedules already identify people via appointments. Never override those links.
        source = sa.table(
            table,
            sa.column("id", sa.BigInteger),
            *(sa.column(name, sa.Text) for name in fields.values()),
            *(sa.column(name, sa.BigInteger) for name in fields),
        )
        query = sa.select(source)
        if table == "shifts":
            plans = sa.table("shift_plans", sa.column("shift_id"))
            query = query.where(~sa.exists().where(plans.c.shift_id == source.c.id))
        rows = db.execute(query)
        updates = []
        for row in rows.mappings():
            ids = {column: owners.get(key(row[source])) for column, source in fields.items()}
            if any(value is not None for value in ids.values()):
                updates.append({"row_id": row["id"], **ids})
        statement = source.update().where(source.c.id == sa.bindparam("row_id"))
        for start in range(0, len(updates), 1000):
            db.execute(statement, updates[start : start + 1000])
    op.create_index("ix_pairs_subject_id", "pairs", ["subject_id"])
    op.create_index("ix_answers_object_id", "answers", ["object_id"])


def downgrade():
    for table, fields in LINKS.items():
        for column in fields:
            op.drop_column(table, column)
