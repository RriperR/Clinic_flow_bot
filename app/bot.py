import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramNetworkError
from aiogram.types import BotCommand

from app.application.shifts.booking import BookingService
from app.container import build_container
from app.error_handlers import GlobalErrorHandler
from app.handlers.admin_handlers import create_admin_router
from app.handlers.admin_panel_handlers import create_admin_panel_router
from app.handlers.agent_handlers import create_agent_router
from app.handlers.booking import create_booking_router
from app.handlers.instrument_transfer_handlers import create_instrument_transfer_router
from app.handlers.knowledge_handlers import create_knowledge_router
from app.handlers.moves_handlers import create_moves_router
from app.handlers.register_handlers import create_register_router
from app.handlers.report_handlers import create_report_router
from app.handlers.shift_admin_handlers import create_shift_admin_router
from app.handlers.shift_handlers import create_shift_router
from app.handlers.survey_handlers import create_survey_router
from app.infrastructure.db.telegram_booking import telegram_booking
from app.logger import setup_logger, setup_telegram_logging, shutdown_telegram_logging
from app.logging_middleware import UserActionLoggingMiddleware


def configure_routes(dp, container):
    settings = container.settings
    if settings.bot.mode in {"login", "transition"}:
        commands = [BotCommand(command="start", description="Войти в Clinic Flow")]
        if settings.bot.mode == "transition":
            dp.include_router(create_booking_router(BookingService(), telegram_booking))
            dp.include_router(create_report_router(container.worker_report))
            commands.extend(
                [
                    BotCommand(command="shift", description="Записаться на смену"),
                    BotCommand(command="report", description="Личная статистика"),
                ]
            )
        dp.include_router(
            create_register_router(
                container.registration,
                app_url=settings.bot.application_url(),
                transition=settings.bot.mode == "transition",
            )
        )
        return commands

    if settings.sheets.main_table:
        dp.include_router(create_admin_router(container.admin_sync, container.admin_access))
    dp.include_router(create_register_router(container.registration))
    dp.include_router(create_survey_router(container.survey_flow))
    dp.include_router(create_shift_router(container.shift_service, container.worker_report))
    dp.include_router(create_report_router(container.worker_report))
    dp.include_router(create_shift_admin_router(container.shift_admin, container.admin_access))
    dp.include_router(create_moves_router(container.instrument_admin))
    dp.include_router(create_instrument_transfer_router(container.instrument_transfer))
    dp.include_router(create_admin_panel_router(container.instrument_admin, container.admin_access))
    dp.include_router(create_knowledge_router(container.knowledge_base))
    dp.include_router(create_agent_router(container.agent, container.shift_service))

    return [
        BotCommand(command="start", description="зарегистрироваться"),
        BotCommand(command="base", description="открыть базу знаний"),
        BotCommand(command="shift", description="выбрать смену"),
        BotCommand(command="report", description="посмотреть отчёт"),
        BotCommand(command="move_instrument", description="перенести инструмент"),
        BotCommand(command="moves", description="история перемещений"),
        BotCommand(command="ask", description="спросить ии-агента"),
        BotCommand(command="stop", description="выключить ии-агента"),
    ]


async def main():
    container = build_container()
    settings = container.settings

    logger = setup_logger("bot", "bot.log")
    setup_logger("reports", "reports.log")
    setup_logger("surveys", "surveys.log")
    logger.addHandler(logging.StreamHandler())

    bot = Bot(token=settings.bot.token)
    setup_telegram_logging(bot, settings.bot.report_chat_id)

    dp = Dispatcher()
    dp.message.filter(lambda message: message.chat.type == ChatType.PRIVATE)
    dp.callback_query.filter(lambda callback: callback.message and callback.message.chat.type == ChatType.PRIVATE)
    action_logging = UserActionLoggingMiddleware(container.worker_repo)
    dp.message.outer_middleware(action_logging)
    dp.callback_query.outer_middleware(action_logging)
    dp.errors.register(GlobalErrorHandler(container.worker_repo))

    commands = configure_routes(dp, container)
    while True:
        try:
            await bot.set_my_commands(commands)
            break
        except TelegramNetworkError:
            logger.warning("Telegram unavailable. Retrying connection in 15 seconds.")
            await asyncio.sleep(15)

    logger.info(
        "Bot started",
        extra={
            "send_to_telegram": True,
            "telegram_message": "🤖 Бот запущен\nстатус: ok",
        },
    )

    try:
        await dp.start_polling(bot)
    finally:
        logger.info(
            "Bot shutdown",
            extra={
                "send_to_telegram": True,
                "telegram_message": "🛑 Бот остановлен\nстатус: ok",
            },
        )
        await shutdown_telegram_logging()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Shutdown")
