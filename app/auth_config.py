"""Enabled sign-in methods, in display order. Independent of bot polling."""

import os
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import urlsplit

CALLS = {"flash_call", "call_check"}
PHONE = CALLS | {"telegram"}


@dataclass(frozen=True)
class AuthConfig:
    methods: tuple[str, ...]
    origin: str
    secret: str = field(repr=False)
    sms_key: str = field(repr=False)

    @property
    def rp_id(self):
        return urlsplit(self.origin).hostname


@lru_cache
def auth_config():
    methods = tuple(dict.fromkeys(x.strip() for x in os.getenv("AUTH_METHODS", "telegram").split(",")))
    secret = os.getenv("AUTH_SECRET", "").strip()
    sms_key = os.getenv("SMS_RU_API_ID", "").strip()
    origin = os.getenv("PASSKEY_ORIGIN", "").rstrip("/")
    if not PHONE.intersection(methods) or set(methods) - PHONE - {"passkey"}:
        raise ValueError("AUTH_METHODS requires a phone login method")
    if CALLS.intersection(methods) and (len(secret) < 32 or not sms_key):
        raise ValueError("Phone login requires AUTH_SECRET and SMS_RU_API_ID")
    if "passkey" in methods:
        url = urlsplit(origin)
        local = url.scheme == "http" and url.hostname == "localhost" and os.getenv("APP_ENV") != "production"
        if (
            not (url.scheme == "https" or local)
            or not url.hostname
            or url.username is not None
            or url.path
            or url.query
            or url.fragment
            or url.port == 0
        ):
            raise ValueError("Set PASSKEY_ORIGIN to the exact HTTPS origin")
    return AuthConfig(methods, origin, secret, sms_key)
