from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import AnswerCallbackQuery, SendMessage
from aiogram.types import Update
from app.bot import configure_routes
from app.config import BotSettings

URL = "https://clinic.test"


@pytest.mark.parametrize("origin", ["", "http://clinic.test", "https://user@clinic.test", URL + "/login"])
def test_login_requires_public_origin(origin):
    with pytest.raises(ValueError):
        BotSettings(BOT_MODE="login", PASSKEY_ORIGIN=origin).application_url()


async def test_login_mode_redirects_even_old_buttons_and_only_binds_own_contact():
    dp = Dispatcher()
    reg = AsyncMock()
    reg.get_by_chat_id.return_value = SimpleNamespace(phone="79000000011")
    settings = SimpleNamespace(bot=BotSettings(BOT_MODE="login", PASSKEY_ORIGIN=URL))
    commands = configure_routes(dp, SimpleNamespace(settings=settings, registration=reg))
    assert [cmd.command for cmd in commands] == ["start"]
    bot = Bot("123:offline")
    bot.session = AsyncMock()
    user = {"id": 42, "first_name": "Test", "is_bot": False}

    async def send(callback=False, **fields):
        bot.session.reset_mock()
        message = {"message_id": 1, "date": 123, "chat": {"type": "private", "id": 42}, "from": user, **fields}
        if callback:
            data = {
                "callback_query": {
                    "id": "test",
                    "from": user,
                    "chat_instance": "1",
                    "message": message,
                    "data": "shift:1",
                }
            }
        else:
            data = {"message": message}
        await dp.feed_update(bot, Update.model_validate({"update_id": 1, **data}))
        methods = [call.args[1] for call in bot.session.await_args_list]
        if callback:
            assert isinstance(methods[0], AnswerCallbackQuery)
        assert isinstance(methods[-1], SendMessage)
        return methods[-1].reply_markup

    for command in ["/shift", "/report", "/admin", "/ask", "текст", "/start"]:
        assert (await send(text=command)).inline_keyboard[0][0].url == URL + "/"
    assert (await send(callback=True)).inline_keyboard[0][0].url == URL + "/"
    reg.get_by_chat_id.return_value = SimpleNamespace(phone=None)
    assert (await send(text="/start")).keyboard[0][0].request_contact
    reg.get_by_chat_id.return_value = None
    assert (await send(text="/start")).keyboard[0][0].request_contact
    contact = {"phone_number": "79000000011", "first_name": "Test"}
    await send(contact=dict(contact, user_id=43))
    reg.register_phone.assert_not_awaited()
    assert (await send(contact=dict(contact, user_id=42))).inline_keyboard[0][0].url == URL + "/"
    reg.register_phone.assert_awaited_once_with(42, "79000000011")
    reg.set_worker_photo.assert_not_awaited()
