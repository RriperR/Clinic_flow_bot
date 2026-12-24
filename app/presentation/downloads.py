from pathlib import Path

from fastapi.responses import FileResponse, RedirectResponse


async def download(storage, key, mime, name=None):
    target = await storage.download(key, mime, name)
    if isinstance(target, Path):
        return FileResponse(
            target,
            media_type=mime,
            filename=name,
            content_disposition_type="attachment" if mime == "application/pdf" else "inline",
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
        )
    return RedirectResponse(target, headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"})
