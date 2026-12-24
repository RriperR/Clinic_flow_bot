"""Extract a bounded text index from uploaded PDFs outside the API process."""

import asyncio
import sys
from pathlib import Path

slots = asyncio.Semaphore(1)


async def extract(path: Path) -> str:
    async with slots:
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(Path(__file__).resolve()),
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(12):
                output, _ = await child.communicate()
        except TimeoutError:
            return ""
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
        return output.decode("utf-8", "replace").replace("\x00", "") if child.returncode == 0 else ""


def parse():
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (9, 10))
    from pypdf import PdfReader

    reader = PdfReader(sys.argv[1])
    remaining = 500_000
    for page in reader.pages:
        text = (page.extract_text() or "").strip()[:remaining]
        if text:
            print(text, flush=True)
            remaining -= len(text)
        if remaining <= 0:
            break


if __name__ == "__main__":
    parse()


async def index(key: str) -> str:
    from app import attachments

    async with attachments.storage.local_file(key) as path:
        return await extract(path)
