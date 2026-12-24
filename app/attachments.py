"""Private PWA attachments. The database only knows opaque object keys."""

import re
from base64 import b64decode
from binascii import Error
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import anyio
from fastapi import HTTPException, Response
from fastapi.responses import FileResponse

from app.media_config import media_settings


class AttachmentStorage(Protocol):
    async def put(self, key: str, chunks: AsyncIterator[bytes]) -> None:
        """Create a new object, cleaning up partial writes on failure."""
        ...

    def local_file(self, key: str) -> AbstractAsyncContextManager[Path]: ...
    async def delete(self, key: str) -> None: ...
    async def exists(self, key: str) -> bool: ...
    async def download(self, key: str, mime: str, name: str | None = None) -> Response: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def _path(self, key: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid attachment key")
        return self.root / key

    async def put(self, key: str, chunks: AsyncIterator[bytes]) -> None:
        path = self._path(key)
        await anyio.Path(self.root).mkdir(exist_ok=True, parents=True)
        file = await anyio.open_file(path, "xb")
        try:
            async with file:
                async for chunk in chunks:
                    await file.write(chunk)
        except BaseException:
            with anyio.CancelScope(shield=True):
                await self.delete(key)
            raise

    async def delete(self, key: str) -> None:
        await anyio.Path(self._path(key)).unlink(missing_ok=True)

    async def exists(self, key: str) -> bool:
        path = anyio.Path(self._path(key))
        return not await path.is_symlink() and await path.is_file()

    @asynccontextmanager
    async def local_file(self, key: str):
        if not await self.exists(key):
            raise HTTPException(404)
        yield self._path(key)

    async def download(self, key: str, mime: str, name: str | None = None) -> Response:
        if not await self.exists(key):
            raise HTTPException(404)
        return FileResponse(
            self._path(key),
            media_type=mime,
            filename=name,
            content_disposition_type="attachment" if mime == "application/pdf" else "inline",
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
        )


def create_storage() -> AttachmentStorage:
    settings = media_settings()
    if settings is None:
        return LocalStorage(Path("uploads"))
    from app.infrastructure.s3 import S3Storage

    return S3Storage(settings)


storage = create_storage()


async def single_chunk(data: bytes) -> AsyncIterator[bytes]:
    yield data


@asynccontextmanager
async def staged(chunks: AsyncIterator[bytes]) -> AsyncGenerator[str]:
    """Keep the object only if the caller successfully commits its database change."""
    key = uuid4().hex
    await storage.put(key, chunks)
    try:
        yield key
    except BaseException:
        with anyio.CancelScope(shield=True):
            await storage.delete(key)
        raise


def jpeg(value):
    try:
        raw = b64decode(value, validate=True)
    except (ValueError, Error) as exc:
        raise HTTPException(422) from exc
    if not raw.startswith(b"\xff\xd8\xff") or not raw.endswith(b"\xff\xd9"):
        raise HTTPException(422)
    return raw


cleanup_errors = (OSError, HTTPException)
