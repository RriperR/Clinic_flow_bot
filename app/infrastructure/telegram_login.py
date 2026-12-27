import logging

import httpx


async def deliver(token, chat_id, code):
    # Avoid logging exceptions containing Bot API URLs (they contain the token).
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            result = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": f"Код входа в Clinic Flow: {code}\nДействует 5 минут. Никому не сообщайте код. "
                    "Если вы не запрашивали вход, проигнорируйте сообщение.",
                    "protect_content": True,
                },
            )
            result.raise_for_status()
    except httpx.HTTPError:
        logging.warning("Telegram login delivery failed")


async def public_username(token: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            response.raise_for_status()
            name = response.json()["result"]["username"]
            if isinstance(name, str) and name.isascii() and name.replace("_", "").isalnum():
                return name
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        logging.warning("Telegram bot name unavailable")
    return None
