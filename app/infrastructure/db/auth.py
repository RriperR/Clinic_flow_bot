from sqlalchemy import select

from app.application.registration.phone import normalize_phone
from app.infrastructure.db.models import Account, LoginIdentity, Worker


async def unique_worker(db, phone):
    # Sheet phones have mixed formatting. Reject ambiguous matches.
    rows = (await db.execute(select(Worker.id, Worker.phone, Worker.chat_id).where(Worker.is_active.is_(True)))).all()
    matches = [row for row in rows if phone and normalize_phone(row.phone) == phone]
    if len(matches) != 1:
        return None
    row = matches[0]
    if not row.chat_id or not row.chat_id.isascii() or not row.chat_id.isdecimal() or row.chat_id.startswith("0"):
        return None
    if sum(other.chat_id == row.chat_id for other in rows) != 1:
        return None
    return row


async def login_worker(db, worker_id):
    worker = await db.get(Worker, worker_id, with_for_update=True)
    if not worker or not worker.is_active:
        return None
    row = await unique_worker(db, normalize_phone(worker.phone))
    if not row or row.id != worker.id:
        return None
    blocked = await db.scalar(select(Account.blocked).where(Account.worker_id == worker.id))
    return None if blocked else worker


async def telegram_identity(db, worker):
    # Only called after a valid OTP, with the worker row locked.
    account = await db.scalar(select(Account).where(Account.worker_id == worker.id).with_for_update())
    if not account:
        account = Account(worker_id=worker.id)
        db.add(account)
        await db.flush()
    if account.blocked:
        return None
    identity = await db.scalar(
        select(LoginIdentity)
        .where(
            LoginIdentity.provider == "telegram",
            (LoginIdentity.account_id == account.id) | (LoginIdentity.subject == worker.chat_id),
        )
        .limit(1)
    )
    phone = normalize_phone(worker.phone)
    if identity:
        if identity.account_id != account.id or identity.subject != worker.chat_id or identity.phone != phone:
            return None
        return identity
    identity = LoginIdentity(account_id=account.id, provider="telegram", subject=worker.chat_id, phone=phone)
    db.add(identity)
    await db.flush()
    return identity
