"""One independent cron probe. Only fixed messages are sent to admin chats."""

import asyncio
import json
import os
import time
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.config import BotSettings, LlmSettings
from app.infrastructure.db.models import AdminUser, async_session, Worker

MESSAGES = {
    "disk": "На диске занято 85% или больше.",
    "ram": "Оперативная память занята на 95% или больше.",
    "release": "Выпуск не завершён. Проверьте CI и журнал выкладки.",
    "bot": "Процесс Telegram-бота остановлен.",
    "metrics": "Не обновляются показатели сервера.",
    "backup": "Ошибка резервного копирования или ротации.",
    "stale": "Успешная резервная копия не отмечена более 26 часов.",
    "check": "Не прошла проверка хранилища резервных копий.",
    "cleanup": "Не удалось завершить очистку старых данных.",
    "web": "Приложение недоступно.",
    "db": "Нет связи с базой данных.",
    "scheduler": "Нет связи с планировщиком.",
    "sync_shifts": "Ошибка импорта расписания.",
    "jobs": "Ошибка фонового задания.",
}


async def recipients(settings):
    chats = set(settings.admin_chat_ids)
    async with async_session() as db:
        holders = select(AdminUser.worker_id).where(AdminUser.worker_id.is_not(None))
        legacy = select(AdminUser.chat_id).where(AdminUser.worker_id.is_(None))
        chats.update(
            await db.scalars(
                select(Worker.chat_id).where(
                    Worker.active_employee, (Worker.id.in_(holders) | Worker.chat_id.in_(legacy))
                )
            )
        )
    return {c for c in chats if c and c.isascii() and c.isdecimal() and not c.startswith("0")}


async def integration_checks(client, token, llm, directory):
    result = {"updated": int(time.time())}
    if token:
        try:
            response = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            result["telegram"] = response.is_success and bool(response.json().get("ok"))
        except (httpx.HTTPError, ValueError, AttributeError):
            result["telegram"] = False
    if llm.api_key and llm.base_url.startswith("https://") and llm.model:
        try:
            response = await client.get(
                llm.base_url + "/models", headers={"Authorization": "Bearer " + llm.api_key}
            )
            if response.is_success:
                models = response.json()["data"]
                result["llm"] = any(item["id"].split("/")[-1] == llm.model for item in models)
            elif response.status_code != 404:
                result["llm"] = False
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            result["llm"] = False
    tmp = directory / "services.tmp"
    tmp.write_text(json.dumps(result))
    tmp.replace(directory / "services.json")


def host_issues(state):
    issues = set()
    if (state / "release.failed").exists():
        issues.add("release")
    if not (state / "public").exists():
        return issues
    try:
        node = json.loads((state / "public/node.json").read_text())
        if not 0 <= time.time() - node["updated"] < 720:
            return issues | {"metrics"}
        if node["disk"] >= 85:
            issues.add("disk")
        if node["ram"] >= 95:
            issues.add("ram")
        if not node["bot"]:
            issues.add("bot")
    except (OSError, KeyError, TypeError, ValueError):
        issues.add("metrics")
    return issues


async def problems(client, state, origin=""):
    issues = {name for name in ("backup", "cleanup", "check") if (state / f"{name}.failed").exists()}
    issues.update(host_issues(state))
    ok = state / "backup.ok"
    since = ok if ok.exists() else state / "monitor.started"
    if "backup" not in issues and time.time() - since.stat().st_mtime > 26 * 3600:
        issues.add("stale")
    try:
        green = (state / "green").exists()
        service = "web_green" if green else "web"
        response = await client.get(f"http://{service}:8148/api/health")
        health = response.json()
        if response.status_code not in (200, 503) or not isinstance(health, dict) or "database" not in health:
            issues.add("web")
        elif health["database"] != "ok":
            issues.add("db")
        else:
            if health.get("scheduler") != "ok":
                issues.add("scheduler")
            for job in health.get("failed", []):
                issues.add(job if job in {"sync_shifts", "cleanup"} else "jobs")
    except (httpx.HTTPError, ValueError):
        issues.add("web")
    if origin.startswith("https://") and not issues.intersection({"db", "web"}):
        try:
            public = await client.get(origin.rstrip("/") + "/api/ready")
            if public.status_code != 200 or public.json() != {"database": "ok"}:
                issues.add("web")
        except (httpx.HTTPError, ValueError):
            issues.add("web")
    return issues


async def notify(client, settings, state, issues, chats):
    path = state / "sent.json"
    sent = json.loads(path.read_text()) if path.exists() else {}
    current = {}
    failed = False
    for chat in sorted(chats):
        previous = set(sent.get(chat, []))
        active = issues.copy()
        if active.intersection({"web", "db"}):
            active.update(previous.intersection({"scheduler", "sync_shifts", "jobs"}))
        added, cleared = active - previous, previous - active
        if added or cleared:
            lines = [MESSAGES[key] for key in sorted(added)]
            if cleared:
                lines.append("Работа восстановлена." if not active else "Часть проблем устранена. Ещё требуют внимания")
                if active:
                    lines.extend(MESSAGES[key] for key in sorted(active - added))
            try:
                response = await client.post(
                    f"https://api.telegram.org/bot{settings.token}/sendMessage",
                    json={"chat_id": chat, "text": "Clinic Flow\n" + "\n".join(lines)},
                )
                if not response.is_success or not response.json().get("ok"):
                    raise ValueError
            except (httpx.HTTPError, ValueError):
                failed = True
                current[chat] = sorted(previous)
                continue
        if active:
            current[chat] = sorted(active)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current))
    tmp.replace(path)
    if failed or (issues and not chats):
        raise SystemExit("Admin alert delivery incomplete")


async def run():
    state = Path("/ops")
    start = state / "monitor.started"
    if not start.exists():
        start.touch()
    settings = BotSettings()
    if not settings.token:
        raise SystemExit("Telegram alerts require BOT_TOKEN")
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        issues = await problems(client, state, os.getenv("PASSKEY_ORIGIN", ""))
        if (state / "public").is_dir():
            await integration_checks(client, settings.token, LlmSettings(), state / "public")
        owner = state / "recipient"
        if owner.is_file():
            chat = owner.read_text().strip()
            if not chat.isascii() or not chat.isdecimal():
                raise SystemExit("Invalid operations recipient")
            await notify(client, settings, state, issues, {chat})
            return
        try:
            async with asyncio.timeout(6):
                chats = await recipients(settings)
        except (TimeoutError, SQLAlchemyError, OSError):
            issues.add("db")
            chats = {c for c in settings.admin_chat_ids if c.isascii() and c.isdecimal() and not c.startswith("0")}
        await notify(client, settings, state, issues, chats)


if __name__ == "__main__":
    asyncio.run(run())
