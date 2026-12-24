"""S3 adapter. Only processes using cloud media import the provider SDK."""

import re
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryFile
from urllib.parse import quote

import anyio
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from app.media_config import S3Settings


class S3Storage:
    def __init__(self, settings: S3Settings):
        self.bucket = settings.bucket
        self.prefix = settings.prefix + "/"
        self.ttl = settings.url_ttl
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.endpoint_url,
            region_name=settings.region,
            aws_access_key_id=settings.access_key_id.get_secret_value(),
            aws_secret_access_key=settings.secret_access_key.get_secret_value(),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": settings.addressing_style},
                connect_timeout=5,
                read_timeout=60,
                retries={"mode": "standard", "total_max_attempts": 3},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def params(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid attachment key")
        return {"Bucket": self.bucket, "Key": self.prefix + key}

    async def put(self, key, chunks):
        # Exhaust the validated stream before publishing. The disk spool bounds RAM and supports SDK retries.
        with TemporaryFile() as raw:
            file = anyio.wrap_file(raw)
            async for chunk in chunks:
                await file.write(chunk)
            await file.seek(0)
            await self._call(self.client.put_object, Body=raw, IfNoneMatch="*", **self.params(key))

    @asynccontextmanager
    async def local_file(self, key):
        def copy(file):
            body = self.client.get_object(**self.params(key))["Body"]
            try:
                for chunk in body.iter_chunks(chunk_size=256 * 1024):
                    file.write(chunk)
                file.flush()
            finally:
                body.close()

        with NamedTemporaryFile() as raw:
            await self._call(copy, file=raw)
            yield Path(raw.name)

    async def delete(self, key):
        await self._call(self.client.delete_object, **self.params(key))

    async def exists(self, key):
        try:
            await self._call(self.client.head_object, **self.params(key))
        except HTTPException as exc:
            if exc.status_code == 404:
                return False
            raise
        return True

    async def download(self, key, mime, name=None):
        if not await self.exists(key):
            raise HTTPException(404)
        disposition = "attachment" if mime == "application/pdf" else "inline"
        if name:
            disposition += "; filename*=UTF-8''" + quote(name, safe="")
        url = self.client.generate_presigned_url(
            "get_object",
            Params={
                **self.params(key),
                "ResponseContentType": mime,
                "ResponseContentDisposition": disposition,
                "ResponseCacheControl": "private, no-store",
            },
            ExpiresIn=self.ttl,
        )
        return RedirectResponse(url, headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"})

    @staticmethod
    async def _call(operation, **kwargs):
        try:
            return await anyio.to_thread.run_sync(partial(operation, **kwargs))
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                raise HTTPException(404) from None
            raise HTTPException(503, "Хранилище временно недоступно") from None
        except BotoCoreError:
            raise HTTPException(503, "Хранилище временно недоступно") from None
