"""Export existing instrument JPEGs before replacing bytea with private object keys."""

import hashlib
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

import sqlalchemy as sa
from alembic import op

revision = "0014_move_photo_keys"
down_revision = "0013_shift_slot_constraint"
ROOT = Path("uploads")


def export(move_id, side, data):
    # Replay after a database rollback must reuse verified files without overwriting anything.
    key = hashlib.sha256(f"{move_id}/{side}/".encode() + data).hexdigest()[:32]
    path = ROOT / key
    if not path.exists():
        with NamedTemporaryFile(dir=ROOT) as temp:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, path)
    if path.is_symlink() or path.read_bytes() != data:
        raise RuntimeError("Instrument photo verification failed")
    return key


def upgrade():
    db = op.get_bind()
    db.execute(sa.text("LOCK TABLE move_photos IN ACCESS EXCLUSIVE MODE"))
    ids = db.scalars(sa.text("SELECT move_id FROM move_photos")).all()
    if ids and (not ROOT.is_dir() or (Path("/.dockerenv").exists() and not ROOT.is_mount())):
        raise RuntimeError("Mount the persistent web uploads volume before migrating instrument photos")
    for side in ("before", "after"):
        op.add_column("move_photos", sa.Column(side + "_key", sa.String(32)))
    for move_id in ids:
        before, after = db.execute(
            sa.text("SELECT before, after FROM move_photos WHERE move_id=:id"), {"id": move_id}
        ).one()
        db.execute(
            sa.text("UPDATE move_photos SET before_key=:b, after_key=:a WHERE move_id=:id"),
            {"id": move_id, "b": export(move_id, "before", before), "a": export(move_id, "after", after)},
        )
    if ids:
        directory = os.open(ROOT, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    for side in ("before", "after"):
        op.alter_column("move_photos", side + "_key", nullable=False)
        op.drop_column("move_photos", side)


def downgrade():
    db = op.get_bind()
    db.execute(sa.text("LOCK TABLE move_photos IN ACCESS EXCLUSIVE MODE"))
    for side in ("before", "after"):
        op.add_column("move_photos", sa.Column(side, sa.LargeBinary))
    for move_id, before, after in db.execute(sa.text("SELECT move_id, before_key, after_key FROM move_photos")):
        for key in (before, after):
            if not re.fullmatch(r"[a-f0-9]{32}", key) or (ROOT / key).is_symlink():
                raise RuntimeError("Invalid instrument photo key")
        db.execute(
            sa.text("UPDATE move_photos SET before=:b, after=:a WHERE move_id=:id"),
            {"id": move_id, "b": (ROOT / before).read_bytes(), "a": (ROOT / after).read_bytes()},
        )
    for side in ("before", "after"):
        op.alter_column("move_photos", side, nullable=False)
        op.drop_column("move_photos", side + "_key")
