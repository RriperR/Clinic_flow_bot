"""Portable, bounded-memory transfer of private attachments. Run with writers stopped."""

import argparse
import re
import sys
import tarfile
from contextlib import closing
from shutil import copyfileobj
from tempfile import TemporaryFile

from app.attachments import LocalStorage, storage


def checked_key(key):
    if not re.fullmatch(r"[a-f0-9]{32}", key):
        raise ValueError("Unexpected object in media archive or storage prefix")
    return key


def entries(store):
    if isinstance(store, LocalStorage):
        if store.root.exists():
            for path in store.root.iterdir():
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Unexpected entry in uploads")
                yield checked_key(path.name), path.stat().st_size
    else:
        pages = store.client.get_paginator("list_objects_v2").paginate(Bucket=store.bucket, Prefix=store.prefix)
        for page in pages:
            for obj in page.get("Contents", []):
                yield checked_key(obj["Key"].removeprefix(store.prefix)), obj["Size"]


def require_empty(store):
    if next(entries(store), None) is not None:
        raise ValueError("Restore requires an empty uploads volume or S3 prefix")


def export_files(store, stream, *, compress=True):
    with tarfile.open(fileobj=stream, mode="w|gz" if compress else "w|") as archive:
        for key, size in entries(store):
            info = tarfile.TarInfo(key)
            info.size = size
            info.mode = 0o600
            if isinstance(store, LocalStorage):
                with (store.root / key).open("rb") as file:
                    archive.addfile(info, file)
            else:
                obj = store.client.get_object(**store.params(key))
                with closing(obj["Body"]) as body:
                    if obj["ContentLength"] != size:
                        raise ValueError("Attachment changed during export")
                    archive.addfile(info, body)


def import_files(store, stream):
    require_empty(store)
    if isinstance(store, LocalStorage):
        store.root.mkdir(exist_ok=True, parents=True)
    with tarfile.open(fileobj=stream, mode="r|gz") as archive:
        for info in archive:
            if info.isdir() and info.name == ".":
                continue  # Historical tar -C uploads . format.
            key = checked_key(info.name.removeprefix("./"))
            if not info.isfile() or not 0 < info.size <= 100 * 1024 * 1024:
                raise ValueError("Invalid media archive member")
            with archive.extractfile(info) as source:
                if isinstance(store, LocalStorage):
                    with (store.root / key).open("xb") as target:
                        copyfileobj(source, target, 1024 * 1024)
                else:
                    with TemporaryFile() as target:
                        copyfileobj(source, target, 1024 * 1024)
                        target.seek(0)
                        store.client.put_object(**store.params(key), Body=target, IfNoneMatch="*")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("export", "stream", "empty", "import"))
    action = parser.parse_args().action
    if action == "empty":
        require_empty(storage)
    elif action in {"export", "stream"}:
        export_files(storage, sys.stdout.buffer, compress=action == "export")
    else:
        import_files(storage, sys.stdin.buffer)
