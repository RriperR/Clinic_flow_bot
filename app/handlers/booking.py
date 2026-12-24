"""Telegram presentation for the same booking commands as the PWA."""

from datetime import date
from typing import Literal

from aiogram import Router
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.domain.shifts.booking import BookingError, ConfirmationRequiredError, Selection
from app.presentation.booking import present

PAGE_SIZE = 8


class Choice(CallbackData, prefix="book"):
    day: int
    slot: str
    action: Literal["list", "branches", "doctors", "doctor", "room", "take", "cancel"]
    target: int = 0
    branch: int = 0
    page: int = 0
    confirmed: bool = False

    def selection(self):
        manual = self.action in {"room", "doctor"}
        return Selection(
            day=date.fromordinal(self.day),
            slot=self.slot,
            action="manual" if manual else self.action,
            target="sterilization" if self.action == "room" else self.target,
            position_id=self.target if self.action == "doctor" else None,
            cabinet_id=self.target if self.action == "room" else None,
            branch_id=self.branch or None,
            extra_confirmed=self.confirmed,
        )


def button(label, choice):
    return [InlineKeyboardButton(text=label, callback_data=choice.pack())]


def menu(view, choice=None):
    if not view["slot"]:
        return "Сейчас нет активной смены.", None
    home = Choice(day=view["day"].toordinal(), slot=view["slot"], action="list")
    choice = choice or home
    current = view["current"]
    if current:
        return f"Ваша смена · {current['name']}", InlineKeyboardMarkup(
            inline_keyboard=[
                button("Отменить запись", home.model_copy(update={"action": "cancel", "target": current["id"]}))
            ]
        )
    back = button("К расписанию", home)
    if choice.action == "branches":
        rows = [
            button(b["name"], home.model_copy(update={"action": "doctors", "branch": b["id"]}))
            for b in view["branches"]
        ]
        return "Выберите филиал врача", InlineKeyboardMarkup(inline_keyboard=[*rows, back])
    doctors = choice.action == "doctors"
    items = view["doctors"] if doctors else view["free"]
    start = max(0, choice.page) * PAGE_SIZE
    rows = []
    for item in items[start : start + PAGE_SIZE]:
        action, target, label = (
            ("doctor", item["id"], item["name"]) if doctors else ("take", item["shift_id"], item["label"])
        )
        rows.append(
            button(label, home.model_copy(update={"action": action, "target": target, "branch": choice.branch}))
        )
    if start:
        rows.append(button("Назад", choice.model_copy(update={"page": choice.page - 1})))
    if start + PAGE_SIZE < len(items):
        rows.append(button("Далее", choice.model_copy(update={"page": choice.page + 1})))
    if doctors:
        rows.append(back)
        title = "Выберите врача"
    else:
        rows.extend(
            button(r["name"], home.model_copy(update={"action": "room", "target": r["id"]})) for r in view["rooms"]
        )
        rows.append(button("Записаться вручную к врачу", home.model_copy(update={"action": "branches"})))
        title = "Выберите смену по расписанию или запишитесь вручную"
    return title, InlineKeyboardMarkup(inline_keyboard=rows)


def create_booking_router(service, session):
    router = Router()

    async def show(user_id, choice=None):
        async with session(user_id) as (store, actor):
            view = present(actor, *await service.options(store, actor))
        if choice and (choice.day != view["day"].toordinal() or choice.slot != view["slot"]):
            raise BookingError("Смена изменилась. Откройте /shift заново.")
        return menu(view, choice)

    @router.message(Command("shift"))
    async def start(message: Message):
        try:
            title, markup = await show(message.from_user.id)
        except BookingError:
            await message.answer("Для записи нужна привязанная карточка ассистента. Проверьте /start.")
            return
        await message.answer(title, reply_markup=markup)

    @router.callback_query(Choice.filter())
    async def select_shift(callback: CallbackQuery, callback_data: Choice):
        choice = callback_data
        markup = None
        try:
            if choice.action in {"list", "branches", "doctors"}:
                title, markup = await show(callback.from_user.id, choice)
            else:
                if not 1 <= choice.day <= date.max.toordinal():
                    raise BookingError
                async with session(callback.from_user.id) as (store, actor):
                    await service.change(store, actor, choice.selection())
                title = (
                    "Запись отменена. Для новой записи нажмите /shift."
                    if choice.action == "cancel"
                    else "Вы записаны. Посмотреть смену или отменить запись можно через /shift."
                )
        except ConfirmationRequiredError as error:
            title = f"{error}. Записаться вместе?"
            markup = InlineKeyboardMarkup(
                inline_keyboard=[
                    button("Да, записаться", choice.model_copy(update={"confirmed": True})),
                    button("К расписанию", Choice(day=choice.day, slot=choice.slot, action="list")),
                ]
            )
        except BookingError as error:
            await callback.answer(str(error) or "Выбор недоступен. Откройте /shift заново.", show_alert=True)
            return
        await callback.answer()
        await callback.message.edit_text(title, reply_markup=markup)

    return router
