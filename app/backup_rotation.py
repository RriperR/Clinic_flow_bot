"""Select only complete scheduled sets. Also runs on the Linux host using Python's standard library."""

import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PAIR = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")
LOCAL = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9]{8}")
FILES = {"db.dump", "uploads.tar.gz", "SHA256SUMS", ".scheduled"}


def expired(names):
    keep = set()
    days, weeks, months = set(), set(), set()
    for name in sorted(names, reverse=True):
        when = (
            datetime.strptime(name.split("-")[0], "%Y%m%dT%H%M%SZ")
            .replace(tzinfo=ZoneInfo("UTC"))
            .astimezone(ZoneInfo("Europe/Moscow"))
        )
        for seen, value, limit in (
            (days, when.date(), 7),
            (weeks, when.isocalendar()[:2], 4),
            (months, (when.year, when.month), 3),
        ):
            if len(seen) < limit and value not in seen:
                keep.add(name)
                seen.add(value)
    return sorted(set(names) - keep)


def restic_ids(snapshots):
    sets = defaultdict(dict)
    for row in snapshots:
        tags = set(row.get("tags") or [])
        if row.get("hostname") != "clinic" or "scheduled" not in tags:
            continue
        (name,) = [t for t in tags if PAIR.fullmatch(t)]
        kind = "db" if "db" in tags else "media"
        expected = {name, "scheduled", kind}
        if kind == "db":
            expected.add("complete")
        if tags != expected:
            continue
        if kind in sets[name] or not re.fullmatch("[0-9a-f]{64}", row["id"]):
            raise ValueError("Invalid or duplicate snapshot")
        sets[name][kind] = row["id"]
    complete = [name for name, pair in sets.items() if len(pair) == 2]
    return [sets[name][kind] for name in expired(complete) for kind in ("db", "media")]


def local(root):
    sets = {}
    for folder in root.iterdir():
        if not LOCAL.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        entries = list(folder.iterdir())
        if {p.name for p in entries} == FILES and all(p.is_file() and not p.is_symlink() for p in entries):
            sets[folder.name] = folder
    for name in expired(sets):
        folder = sets[name]
        for filename in FILES:
            (folder / filename).unlink()
        folder.rmdir()


if __name__ == "__main__":
    if sys.argv[1:] == ["restic"]:
        print(*restic_ids(json.load(sys.stdin)), sep="\n")
    elif len(sys.argv) == 3 and sys.argv[1] == "local":
        local(Path(sys.argv[2]))
    else:
        raise SystemExit("Expected restic or local PATH")
