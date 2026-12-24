"""Production validation. Never echo configuration values on failure."""

import argparse
import asyncio
import os
import re
from ipaddress import ip_address, ip_network
from urllib.parse import urlsplit

from google.oauth2.service_account import Credentials
from pydantic import ValidationError

from app.auth_config import auth_config
from app.config import load_settings
from app.infrastructure.sheets.gateway import book_id, SheetsGateway
from app.media_config import media_settings


def validate(settings, *, remote_bot=False):
    errors = []
    if os.getenv("APP_ENV") != "production" or os.getenv("LOCAL_DEMO", "0") != "0":
        errors.append("APP_ENV / LOCAL_DEMO")
    needs_bot = remote_bot or os.getenv("PWA_ONLY") != "1"
    if needs_bot and settings.bot.mode in {"login", "transition"}:
        try:
            settings.bot.application_url()
        except ValueError:
            errors.append("PASSKEY_ORIGIN")
    if not remote_bot:
        try:
            methods = auth_config().methods
            needs_bot = needs_bot or "telegram" in methods
        except ValueError:
            errors.append("AUTH_METHODS / AUTH_SECRET / SMS_RU_API_ID / PASSKEY_ORIGIN")
    if needs_bot and not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", settings.bot.token):
        errors.append("BOT_TOKEN")
    if any(not value.isdecimal() for value in settings.bot.admin_chat_ids):
        errors.append("ADMIN_CHAT_IDS")
    if not all(v.strip() for v in (settings.db.user, settings.db.name, settings.db.password)):
        errors.append("DB_USER / DB_NAME / DB_PASSWORD")
    try:
        if remote_bot:
            address = ip_address(settings.db.host)
            if not any(address in ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
                raise ValueError
        else:
            for host in os.getenv("FORWARDED_ALLOW_IPS", "").split(","):
                ip_address(host.strip())
    except ValueError:
        errors.append("BOT_DB_HOST" if remote_bot else "FORWARDED_ALLOW_IPS")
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
    if not remote_bot:
        try:
            media_settings()
        except ValueError:
            errors.append("MEDIA_BACKEND / S3_*")
    return errors


async def check_shared_db(settings):
    import asyncpg
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    expected = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    db = settings.db
    try:
        conn = await asyncpg.connect(
            host=db.host,
            port=db.port,
            user=db.user,
            password=db.password,
            database=db.name,
            timeout=8,
            command_timeout=8,
        )
        try:
            rows = await conn.fetch("SELECT version_num FROM alembic_version")
            if [r[0] for r in rows] != [expected]:
                raise SystemExit("Shared DB revision mismatch. Migrate on the application host first.")
            await conn.execute("SELECT id FROM workers LIMIT 0")
        finally:
            await conn.close()
    except (OSError, asyncpg.PostgresError) as exc:
        raise SystemExit(f"Shared DB check failed ({type(exc).__name__})") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bot", action="store_true")
    args = parser.parse_args()
    try:
        settings = load_settings()
        problems = validate(settings, remote_bot=args.bot)
    except ValidationError as exc:
        problems = [".".join(map(str, e["loc"])) for e in exc.errors()]
    if problems:
        raise SystemExit("Invalid production configuration: " + ", ".join(problems))
    if args.bot:
        asyncio.run(check_shared_db(settings))
    print("Production configuration OK")
