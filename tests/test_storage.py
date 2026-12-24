from io import BytesIO
from tarfile import TarInfo
from urllib.parse import parse_qs, urlsplit

import pytest
from app import attachments
from app.application.errors import MissingError
from app.media_archive import export_files, import_files
from app.media_config import media_settings
from app.presentation.downloads import download
from fastapi import HTTPException
from moto import mock_aws


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("MEDIA_BACKEND", "s3")
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://s3.amazonaws.com")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("S3_REGION", "us-east-1")
    monkeypatch.setenv("S3_BUCKET", "clinic-test")
    monkeypatch.setenv("S3_PREFIX", "private/test")
    monkeypatch.setenv("S3_URL_TTL", "300")
    with mock_aws():
        store = attachments.create_storage()
        store.client.create_bucket(Bucket=store.bucket)
        monkeypatch.setattr(attachments, "storage", store)
        yield store


async def test_s3_signed_download_and_cleanup(s3):
    async with attachments.staged(attachments.single_chunk(b"%PDF-1")) as key:
        assert await s3.exists(key)
    async with s3.local_file(key) as path:
        assert path.read_bytes() == b"%PDF-1"
    assert not path.exists()
    response = await download(s3, key, "application/pdf", "Файл.pdf")
    url = urlsplit(response.headers["location"])
    assert url.path == f"/clinic-test/private/test/{key}"
    args = parse_qs(url.query)
    assert args["X-Amz-Expires"] == ["300"]
    assert args["response-content-type"] == ["application/pdf"]
    assert args["response-content-disposition"][0].startswith("attachment")
    assert "no-store" in response.headers["cache-control"]
    await s3.delete(key)
    with pytest.raises(MissingError):
        await s3.download(key, "image/jpeg")

    with pytest.raises(RuntimeError):
        async with attachments.staged(attachments.single_chunk(b"photo")) as other:
            raise RuntimeError
    assert not await s3.exists(other)


async def test_rejected_stream_never_published(s3):
    async def invalid():
        yield b"bad"
        raise HTTPException(415)

    with pytest.raises(HTTPException):
        await s3.put("1" * 32, invalid())
    assert not await s3.exists("1" * 32)


def test_portable_media_archive(s3, tmp_path):
    source = attachments.LocalStorage(tmp_path / "source")
    source.root.mkdir()
    key = "a" * 32
    data = b"demo" * 300000
    (source.root / key).write_bytes(data)
    local_archive = BytesIO()
    export_files(source, local_archive)
    import_files(s3, BytesIO(local_archive.getvalue()))
    with pytest.raises(ValueError, match="empty"):
        import_files(s3, BytesIO(local_archive.getvalue()))
    remote_archive = BytesIO()
    export_files(s3, remote_archive)
    target = attachments.LocalStorage(tmp_path / "dest")
    import_files(target, BytesIO(remote_archive.getvalue()))
    assert (target.root / key).read_bytes() == data


def test_reject_unsafe_archive(s3):
    import tarfile

    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        archive.addfile(TarInfo("../bad"))
    with pytest.raises(ValueError, match="Unexpected"):
        import_files(s3, BytesIO(stream.getvalue()))


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MEDIA_BACKEND", "unknown"),
        ("S3_ENDPOINT_URL", "http://example.test"),
        ("S3_ENDPOINT_URL", "https://key@example.test"),
        ("S3_SECRET_ACCESS_KEY", ""),
        ("S3_PREFIX", "../bad"),
        ("S3_URL_TTL", "86400"),
    ],
)
def test_invalid_settings(s3, name, value, monkeypatch):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        media_settings()
