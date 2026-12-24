import time

from app.application import errors
from app.application.registration.login import LIFETIME, session_hash
from app.application.registration.ports_identity import IdentityStore


def handle(digest):
    return session_hash("session:" + digest)


async def sessions(store: IdentityStore, worker_id, current):
    rows = await store.sessions(worker_id, current, time.time())
    return [
        dict(
            id=handle(s.digest),
            current=s.digest == current,
            device=s.device or "Устройство не определено",
            method=method,
            started=s.expires - LIFETIME,
        )
        for s, method in rows
    ]


async def revoke(store: IdentityStore, worker_id, current, session_id):
    digest = None
    if session_id != "all":
        digests = await store.digests(worker_id, time.time())
        digest = next((d for d in digests if handle(d) == session_id), None)
        if not digest:
            raise errors.MissingError
        if digest == current:
            raise errors.ConflictError
    await store.revoke(worker_id, digest)
    await store.commit()
