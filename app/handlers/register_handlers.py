from aiogram import F, Router
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from app.application.registration.use_case import RegistrationService
from app.logger import setup_logger

logger = setup_logger("reg_handlers", "reg.log")


class RegistrationState(StatesGroup):
    waiting_photo = State()


def create_register_router(registration: RegistrationService, *, app_url: str = "", transition: bool = False) -> Router:
    router = Router()

    async def redirect(message: Message, *, linked: bool = False):
        intro = (
            "Здесь доступны /shift для записи на смену и /report для личной статистики. Остальное в Clinic Flow."
            if transition
            else "Смены, отчёты и база знаний теперь в Clinic Flow."
        )
        await message.answer(
            f"{intro}\n"
            f"Откройте {app_url} в Safari или Chrome и добавьте приложение на главный экран.\n"
            "Для входа введите номер телефона в приложении. Код придёт сюда."
            + ("" if linked else " Если номер ещё не привязан, нажмите /start."),
            disable_web_page_preview=True,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Открыть Clinic Flow", url=app_url)]]
            ),
        )

    @router.message(CommandStart(), F.chat.type == "private")
    async def start(message: Message, state: FSMContext):
        await state.clear()
        worker = await registration.get_by_chat_id(message.from_user.id)
        if worker and (worker.phone or "").strip():
            if app_url:
                return await redirect(message, linked=True)
            await message.answer(
                "Вы уже зарегистрированы. Запросите код в Clinic Flow.", reply_markup=ReplyKeyboardRemove()
            )
            return
        await message.answer(
            "В вашей карточке нет телефона. Поделитесь своим номером, чтобы войти в Clinic Flow."
            if worker
            else "Для регистрации поделитесь своим номером из списка сотрудников клиники.",
            reply_markup=ReplyKeyboardMarkup(
                keyboard=[[KeyboardButton(text="Поделиться номером", request_contact=True)]],
                resize_keyboard=True,
                one_time_keyboard=True,
            ),
        )

    @router.message(F.contact, F.chat.type == "private")
    async def register_contact(message: Message, state: FSMContext):
        contact = message.contact
        if not contact or not message.from_user or contact.user_id != message.from_user.id or message.forward_origin:
            await message.answer("Используйте кнопку «Поделиться номером» после /start.")
            return
        if not await registration.register_phone(message.from_user.id, contact.phone_number):
            await message.answer("Не удалось привязать номер. Проверьте данные у администратора клиники.")
            return
        if app_url:
            await state.clear()
            await message.answer("Номер привязан.", reply_markup=ReplyKeyboardRemove())
            return await redirect(message, linked=True)
        await message.answer(
            "Готово! Можно запросить код в Clinic Flow. Если хотите, отправьте фото для профиля.",
            reply_markup=ReplyKeyboardRemove(),
        )
        await state.set_state(RegistrationState.waiting_photo)

    if app_url:
        router.message.register(redirect, F.chat.type == "private")

        @router.callback_query(F.message.chat.type == "private")
        async def old_button(callback: CallbackQuery):
            await callback.answer()
            await redirect(callback.message)

        return router

    @router.message(StateFilter(RegistrationState.waiting_photo), F.photo)
    async def handle_worker_photo(message: Message, state: FSMContext):
        photo = message.photo[-1]
        file_id = photo.file_id

        worker = await registration.get_by_chat_id(message.from_user.id)

        if not worker:
            inactive = await registration.get_by_chat_id(message.from_user.id, include_inactive=True)
            if inactive and not inactive.is_active:
                await message.answer("Ваш аккаунт деактивирован. Обратитесь к администратору.")
            else:
                await message.answer("Для регистрации отправьте /start.")
            await state.clear()
            return

        try:
            await registration.set_worker_photo(worker.id, file_id)
            await message.answer("Фото сохранено. Спасибо!")
            await state.clear()
        except Exception:
            await message.answer("Не удалось сохранить фото, попробуй позже.")
            await state.clear()

    return router
