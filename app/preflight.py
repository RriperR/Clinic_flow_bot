"""Offline production validation. Never echo configuration values on failure."""

import os
import re
from ipaddress import ip_address
from urllib.parse import urlsplit

from google.oauth2.service_account import Credentials
from pydantic import ValidationError

from app.config import load_settings
from app.infrastructure.sheets.gateway import book_id, SheetsGateway


def validate(settings):
    errors = []
    if os.getenv("APP_ENV") != "production" or os.getenv("LOCAL_DEMO", "0") != "0":
        errors.append("APP_ENV / LOCAL_DEMO")
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", settings.bot.token):
        errors.append("BOT_TOKEN")
    if any(not value.isdecimal() for value in settings.bot.admin_chat_ids):
        errors.append("ADMIN_CHAT_IDS")
    if not all(v.strip() for v in (settings.db.user, settings.db.name, settings.db.password)):
        errors.append("DB_USER / DB_NAME / DB_PASSWORD")
    try:
        for host in os.getenv("FORWARDED_ALLOW_IPS", "").split(","):
            ip_address(host.strip())
    except ValueError:
        errors.append("FORWARDED_ALLOW_IPS")
    llm = settings.llm
    if llm.api_key or llm.model or llm.base_url:
        url = urlsplit(llm.base_url)
        if not (
            llm.api_key.strip()
            and llm.model.strip()
            and url.scheme == "https"
            and url.hostname
            and llm.max_tokens > 0
            and llm.timeout > 0
        ):
            errors.append("LLM_API_KEY / LLM_MODEL / LLM_BASE_URL / LLM_TIMEOUT / LLM_MAX_TOKENS")
    for key in ("FEEDBACK_FOR_DOCTOR_ID", "FEEDBACK_FOR_ASSISTANT_ID"):
        if os.getenv(key) and not re.fullmatch(r"-?\d+", os.environ[key]):
            errors.append(key)
    sheets = settings.sheets
    if sheets.main_table or sheets.schedule_table:
        try:
            SheetsGateway(sheets)
            for ref in (sheets.main_table, sheets.schedule_table):
                if ref and len(book_id(ref)) < 25:
                    raise ValueError
        except ValueError:
            errors.append("GOOGLE_SCHEDULE_SPREADSHEET_ID / GOOGLE_BOT_SPREADSHEET_ID")
        try:
            Credentials.from_service_account_file(str(sheets.credentials_path))
        except (OSError, ValueError, TypeError, KeyError):
            errors.append("GOOGLE_KEY_FILE")
    return errors


if __name__ == "__main__":
    try:
        problems = validate(load_settings())
    except ValidationError as exc:
        problems = [".".join(map(str, e["loc"])) for e in exc.errors()]
    if problems:
        raise SystemExit("Invalid production configuration: " + ", ".join(problems))
    print("Production configuration OK")
