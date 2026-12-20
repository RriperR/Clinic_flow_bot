"""Offline-only bootstraps for the isolated Docker benchmark."""

import asyncio
import sys
from datetime import date

import httpx


async def deliver(chat_id, code):
    async with httpx.AsyncClient(trust_env=False) as client:
        await client.post("http://127.0.0.1:8899/", json={"id": chat_id, "code": code})


async def no_commands(*args, **kwargs):
    return True


async def idle(*args, **kwargs):
    print("Bot ready (offline)", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    if sys.argv[1] == "bot":
        from app import bot

        bot.Bot.set_my_commands = no_commands
        bot.Dispatcher.start_polling = idle
        asyncio.run(bot.main())
    else:
        import uvicorn
        from app import web_auth, web_shifts
        from app.web import app

        web_auth.deliver = deliver
        web_shifts.service.guess_shift_type_from_now = lambda: ("morning", date.today())
        uvicorn.run(app, host="127.0.0.1", port=8148, access_log=False, forwarded_allow_ips="127.0.0.1")
