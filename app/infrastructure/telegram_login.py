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
