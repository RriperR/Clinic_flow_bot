"""SMS.RU call verification. Never expose provider IDs, API keys or raw errors."""

import re

import httpx

from app.application.registration.ports_identity import CallUnavailableError as CallUnavailableError


class SmsRu:
    def __init__(self, key):
        self.key = key

    async def _request(self, path, **params):
        try:
            async with httpx.AsyncClient(timeout=7) as client:
                response = await client.post("https://sms.ru/" + path, data={"api_id": self.key, "json": "1", **params})
                response.raise_for_status()
                result = response.json()
        except (httpx.HTTPError, ValueError):
            raise CallUnavailableError from None
        if not isinstance(result, dict) or result.get("status") != "OK":
            raise CallUnavailableError
        return result

    async def flash(self, phone, ip):
        data = await self._request("code/call", phone=phone, ip=ip)
        code = str(data.get("code", ""))
        if not re.fullmatch("[0-9]{4}", code):
            raise CallUnavailableError
        return code

    async def start(self, phone):
        data = await self._request("callcheck/add", phone=phone)
        ref = data.get("check_id")
        number = str(data.get("call_phone", "")).lstrip("+")
        if not isinstance(ref, str) or not 1 <= len(ref) <= 128 or not re.fullmatch("7[0-9]{10}", number):
            raise CallUnavailableError
        backup = str(data.get("call_phone2", "")).lstrip("+")
        return ref, "+" + number, "+" + backup if re.fullmatch("7[0-9]{10}", backup) else None

    async def status(self, ref):
        data = await self._request("callcheck/status", check_id=ref)
        status = str(data.get("check_status"))
        if status not in {"400", "401", "402"}:
            raise CallUnavailableError
        return {"400": "pending", "401": "confirmed", "402": "expired"}[status]
