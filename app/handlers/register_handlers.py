from aiogram import F, Router
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove

from app.application.registration.use_case import RegistrationService
from app.logger import setup_logger

logger = setup_logger("reg_handlers", "reg.log")


class RegistrationState(StatesGroup):
    waiting_photo = State()


def create_register_router(registration: RegistrationService) -> Router:
    router = Router()

    @router.message(CommandStart(), F.chat.type == "private")
    async def start(message: Message, state: FSMContext):
        await state.clear()
        if await registration.get_by_chat_id(message.from_user.id):
            await message.answer(
                "Вы уже зарегистрированы. Запросите код в Clinic Flow.", reply_markup=ReplyKeyboardRemove()
            )
            return
        await message.answer(
            "Для регистрации поделитесь своим номером из списка сотрудников клиники.",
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
        await message.answer(
            "Готово! Можно запросить код в Clinic Flow. Если хотите, отправьте фото для профиля.",
            reply_markup=ReplyKeyboardRemove(),
        )
        await state.set_state(RegistrationState.waiting_photo)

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
