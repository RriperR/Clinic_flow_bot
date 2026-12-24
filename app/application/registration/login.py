import hashlib
import hmac
import logging
import secrets
import time

from app.application import errors
from app.application.registration.phone import normalize_phone
from app.application.registration.ports_identity import CallUnavailableError, IdentityStore, Transactions
from app.domain.login import CALLS

LIFETIME = 30 * 86400


def session_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class LoginService:
    def __init__(self, transactions: Transactions, config, token, calls, deliver, *, ip, device, digest):
        self.transactions = transactions
        self.config = config
        self.token = token
        self.calls = calls
        self.deliver = deliver
        self.ip = ip
        self.device = device
        self.digest = digest
        self.session_token = None

    def issue_session(self, store: IdentityStore, identity, *, passkey_id=None):
        self.session_token = secrets.token_urlsafe(32)
        store.add_session(
            digest=session_hash(self.session_token),
            identity_id=identity.id,
            expires=int(time.time()) + LIFETIME,
            device=self.device,
            passkey_id=passkey_id,
        )

    def code_hash(self, challenge, code, worker, method):
        return hmac.digest(
            (self.config.secret or self.token).encode(),
            f"clinic-login:{method}:{worker.id}:{worker.phone}:{worker.chat_id}:{challenge}:{code}".encode(),
            "sha256",
        ).hex()

    async def check_rate(self, action, limit, *, subject=None, minutes=1):
        # Uvicorn resolves trusted proxies. Never read a client-supplied forwarding header here.
        client = subject or (self.ip or "unknown")
        key = hmac.digest(
            (self.config.secret or self.token).encode(), f"login:{action}:{client}".encode(), "sha256"
        ).hex()
        now = int(time.time())
        minute = now // 60 // minutes * minutes
        async with self.transactions(write=True) as store:
            count = await store.count(key, minute)
        if count > limit:
            raise errors.RateLimitError(minutes * 60 - now % (minutes * 60))

    async def valid_worker(self, store: IdentityStore, identity):
        if not identity or identity.provider not in self.config.methods:
            return None
        account = await store.account(identity.account_id)
        if not account or account.blocked:
            return None
        row = await store.find(identity.phone, identity.provider)
        if row and row.id == account.worker_id and (identity.provider != "telegram" or row.chat_id == identity.subject):
            return await store.worker(row.id)
        return None

    async def flash_delivery(self, phone, ip, challenge):
        try:
            code = await self.calls().flash(phone, ip)
        except CallUnavailableError:
            logging.warning("Flash call unavailable")
            return
        async with self.transactions(write=True) as store:
            pair = await store.flash_target(challenge)
            if pair:
                record, worker = pair
                if normalize_phone(worker.phone) == phone:
                    record.digest = self.code_hash(challenge, code, worker, "flash_call")

    async def outgoing(self, phone, challenge, now):
        # The number to dial and polling behavior must not reveal directory membership.
        await self.reserve_outgoing(phone, challenge, now)
        try:
            ref, number, backup = await self.calls().start(phone)
        except CallUnavailableError:
            raise errors.UnavailableError() from None
        async with self.transactions(write=True) as store:
            pending = await store.outgoing(challenge)
            if not pending:
                raise errors.ConflictError()
            pending.reference = ref
        return {"challenge": challenge, "number": number, "backup": backup}

    async def reserve_outgoing(self, phone, challenge, now):
        digest = hmac.digest(self.config.secret.encode(), f"outgoing:{phone}".encode(), "sha256").hex()
        async with self.transactions(write=True) as store:
            if not await store.reserve(digest, challenge, now, now - 60):
                raise errors.RateLimitError()
            row = await store.find(phone, "call_check")
            worker = await store.lock_worker(row.id, "call_check") if row else None
            if worker and normalize_phone(worker.phone) == phone:
                record = await store.code(worker.id) or store.new_code(worker_id=worker.id)
                record.challenge = challenge
                record.method = "call_check"
                record.digest = self.code_hash(challenge, "confirmed", worker, record.method)
                record.issued = now
                record.attempts = 1

    async def request_code(self, data, enqueue):
        method = data.method
        if method not in self.config.methods:
            raise errors.DeniedError()
        await self.check_rate("request", 100)
        if method == "telegram" and not self.token:
            raise errors.UnavailableError()
        challenge = secrets.token_urlsafe(24)
        reply = {"challenge": challenge}
        phone = normalize_phone(data.phone)
        if method in CALLS:
            if not phone or not phone.startswith("79"):
                raise errors.InvalidInputError()
            await self.check_rate("calls", 5, subject=phone, minutes=60)
        now = int(time.time())
        if method == "call_check":
            await self.check_rate("outgoing_budget", 100, subject="clinic", minutes=1440)
            return await self.outgoing(phone, challenge, now)
        async with self.transactions(write=True) as store:
            row = await store.find(phone, method)
            worker = await store.lock_worker(row.id, method) if row else None
            if not worker or normalize_phone(worker.phone) != phone:
                return reply
            old = await store.code(worker.id)
            if old and old.issued > now - 60:
                return reply
            record = old or store.new_code(worker_id=worker.id)
            record.challenge = challenge
            record.method = method
            record.digest = ""
            record.issued = now
            record.attempts = 5 if method == "telegram" else 3
            if method == "telegram":
                code = f"{secrets.randbelow(1000000):06d}"
                record.digest = self.code_hash(challenge, code, worker, method)
                enqueue(self.deliver, worker.chat_id, code)
        if method in CALLS:
            await self.check_rate("call_budget", 100, subject="clinic", minutes=1440)
        if method == "flash_call":
            enqueue(self.flash_delivery, phone, self.ip, challenge)
        return reply

    async def complete(self, challenge, *, code=None, confirmed=False):
        now = int(time.time())
        async with self.transactions(write=True) as store:
            row = await store.challenge(challenge)
            if not row or row.method not in self.config.methods or (row.method == "telegram" and not self.token):
                raise errors.UnauthorizedError()
            worker = await store.lock_worker(row.worker_id, row.method)
            if not worker:
                raise errors.UnauthorizedError()
            record = await store.code(worker.id)
            if not record or record.challenge != challenge or record.attempts <= 0 or record.issued <= now - 300:
                raise errors.UnauthorizedError()
            if record.method == "call_check":
                if not confirmed:
                    raise errors.UnauthorizedError()
            elif confirmed or not code or not record.digest:
                raise errors.UnauthorizedError()
            record.attempts -= 1
            if hmac.compare_digest(
                record.digest, self.code_hash(challenge, "confirmed" if confirmed else code, worker, record.method)
            ):
                identity = await store.login(worker, record.method)
                if not identity:
                    raise errors.UnauthorizedError()
                record.attempts = 0
                self.issue_session(store, identity)
                return {"name": worker.full_name}
        raise errors.UnauthorizedError()

    async def verify(self, data):
        await self.check_rate("verify", 60)
        return await self.complete(data.challenge, code=data.code)

    async def call_status(self, data):
        if "call_check" not in self.config.methods:
            raise errors.DeniedError()
        await self.check_rate("poll", 120)
        await self.check_rate("poll_one", 20, subject=data.challenge)
        async with self.transactions() as store:
            ref = await store.reference(data.challenge, int(time.time()) - 300)
        if not ref:
            raise errors.UnauthorizedError()
        try:
            status = await self.calls().status(ref)
        except CallUnavailableError:
            raise errors.UnavailableError() from None
        if status != "pending":
            async with self.transactions(write=True) as store:
                consumed = await store.consume_call(data.challenge, ref)
                if not consumed:
                    raise errors.UnauthorizedError()
        if status == "expired":
            raise errors.UnauthorizedError()
        if status == "confirmed":
            await self.complete(data.challenge, confirmed=True)
        return {"status": status}

    async def logout(self):
        async with self.transactions(write=True) as store:
            await store.logout(self.digest)

    async def authenticated(self, store: IdentityStore):
        session = await store.session_by_digest(self.digest)
        if session and session.expires > time.time():
            worker = await self.valid_worker(store, await store.identity(session.identity_id))
            if worker:
                return worker
        raise errors.UnauthorizedError()
