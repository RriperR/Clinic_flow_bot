from sqlalchemy import select, text

from app.application.registration.phone import normalize_phone
from app.infrastructure.db.models import Account, LoginIdentity, Worker


async def lock_phone(db, phone: str):
    """Serialize claims from both staff editing and Telegram before locking worker rows."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:phone)"), {"phone": int(phone)})


async def unique_worker(db, phone, method="telegram"):
    # Sheet phones have mixed formatting. Reject ambiguous matches.
    rows = (await db.execute(select(Worker.id, Worker.phone, Worker.chat_id).where(Worker.active_employee))).all()
    matches = [row for row in rows if phone and normalize_phone(row.phone) == phone]
    if len(matches) != 1:
        return None
    row = matches[0]
    if row.chat_id and sum(other.chat_id == row.chat_id for other in rows) != 1:
        return None
    if method != "telegram":
        return row
    if not row.chat_id or not row.chat_id.isascii() or not row.chat_id.isdecimal() or row.chat_id.startswith("0"):
        return None
    return row


async def login_worker(db, worker_id, method="telegram"):
    worker = await db.get(Worker, worker_id, with_for_update=True)
    if not worker or not worker.active_employee:
        return None
    row = await unique_worker(db, normalize_phone(worker.phone), method)
    if not row or row.id != worker.id:
        return None
    blocked = await db.scalar(select(Account.blocked).where(Account.worker_id == worker.id))
    return None if blocked else worker


async def login_identity(db, worker, method):
    # Only called after a valid OTP, with the worker row locked.
    account = await db.scalar(select(Account).where(Account.worker_id == worker.id).with_for_update())
    if not account:
        account = Account(worker_id=worker.id)
        db.add(account)
        await db.flush()
    if account.blocked:
        return None
    phone = normalize_phone(worker.phone)
    subject = worker.chat_id if method == "telegram" else phone
    identity = await db.scalar(
        select(LoginIdentity)
        .where(
            LoginIdentity.provider == method,
            (LoginIdentity.account_id == account.id) | (LoginIdentity.subject == subject),
        )
        .limit(1)
    )
    if identity:
        if identity.account_id != account.id or identity.subject != subject or identity.phone != phone:
            return None
        return identity
    identity = LoginIdentity(account_id=account.id, provider=method, subject=subject, phone=phone)
    db.add(identity)
    await db.flush()
    return identity
