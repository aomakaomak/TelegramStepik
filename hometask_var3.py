import asyncio
import os
from typing import Any

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

load_dotenv()

TOKEN = os.getenv("TOKEN")
SUPPORT_URL = os.getenv("SUPPORT_URL")  # пример: https://t.me/your_username

if not TOKEN:
    raise RuntimeError("Переменная окружения TOKEN не задана (проверьте .env или окружение).")

dp = Dispatcher()

# Товары
COURSES = {
    "python": {"title": "Курс по Python", "price": 1990},
    "aiogram": {"title": "Курс по Aiogram", "price": 2490},
    "telebot": {"title": "Курс по Telebot", "price": 1790},
    "django": {"title": "Курс по Django", "price": 2990},
}

# Стартовый баланс
START_BALANCE = 5000

# Память "как БД" (всё сотрётся при перезапуске бота)
# user_id -> {"balance": int, "purchases": list[str]}
USERS: dict[int, dict[str, Any]] = {}


def get_user_data(user_id: int) -> dict[str, Any]:
    if user_id not in USERS:
        USERS[user_id] = {"balance": START_BALANCE, "purchases": []}
    return USERS[user_id]


async def safe_edit(message: types.Message, text: str, reply_markup: InlineKeyboardMarkup) -> None:
    """
    Аккуратно редактируем сообщение.
    Иногда Telegram ругается "message is not modified", если нажали ту же кнопку повторно.
    """
    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return
        raise


def main_menu_inline_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="каталог", callback_data="menu:catalog")
    kb.button(text="профиль", callback_data="menu:profile")
    kb.button(text="тех. поддержка", callback_data="menu:support")
    kb.button(text="о нас", callback_data="menu:about")
    kb.adjust(1)
    return kb.as_markup()


def catalog_inline_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Курс по Python", callback_data="course:python")
    kb.button(text="Курс по Aiogram", callback_data="course:aiogram")
    kb.button(text="Курс по Telebot", callback_data="course:telebot")
    kb.button(text="Курс по Django", callback_data="course:django")
    kb.adjust(2)
    kb.row(InlineKeyboardButton(text="Назад в меню", callback_data="back:menu"))
    return kb.as_markup()


def course_card_kb(course_key: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Купить", callback_data=f"buy:{course_key}")
    kb.button(text="Назад в каталог", callback_data="back:catalog")
    kb.button(text="Назад в меню", callback_data="back:menu")
    kb.adjust(1)
    return kb.as_markup()


def purchased_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Назад в каталог", callback_data="back:catalog")
    kb.button(text="Назад в меню", callback_data="back:menu")
    kb.adjust(1)
    return kb.as_markup()


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Назад в меню", callback_data="back:menu")]]
    )


def support_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if SUPPORT_URL:
        kb.row(InlineKeyboardButton(text="Написать разработчику", url=SUPPORT_URL))
    kb.row(InlineKeyboardButton(text="Назад в меню", callback_data="back:menu"))
    return kb.as_markup()


def must_have_message(callback: types.CallbackQuery) -> types.Message | None:
    return callback.message


def menu_text() -> str:
    return "Главное меню\n\nВыберите раздел:"


@dp.message(CommandStart())
async def cmd_start(message: types.Message) -> None:
    user_id = message.from_user.id if message.from_user else 0
    get_user_data(user_id)  # создаём профиль в памяти при первом /start
    await message.answer(
        "Привет! 👋\nЭто бот-магазин курсов.\n\nВыберите раздел:",
        reply_markup=main_menu_inline_kb(),
    )


# ---------- Главное меню (переходы) ----------
@dp.callback_query(F.data == "menu:catalog")
async def menu_catalog(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    await safe_edit(msg, "Каталог курсов:\nВыберите курс:", catalog_inline_kb())
    await callback.answer()


@dp.callback_query(F.data == "menu:profile")
async def menu_profile(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    user = callback.from_user
    user_id = user.id if user else 0
    full_name = user.full_name if user else "Пользователь"

    data = get_user_data(user_id)
    balance = data["balance"]
    purchases: list[str] = data["purchases"]

    if purchases:
        purchases_text = "\n".join(f"• {p}" for p in purchases)
    else:
        purchases_text = "Покупок нет."

    text = (
        "👤 Профиль\n"
        f"Имя: {full_name}\n"
        f"User ID: {user_id}\n"
        f"Баланс: {balance} ₽\n\n"
        "🧾 Покупки:\n"
        f"{purchases_text}"
    )

    await safe_edit(msg, text, back_to_menu_kb())
    await callback.answer()


@dp.callback_query(F.data == "menu:support")
async def menu_support(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    if SUPPORT_URL:
        text = "🛠 Тех. поддержка\nНажмите кнопку ниже, чтобы связаться с разработчиком."
    else:
        text = (
            "🛠 Тех. поддержка\n"
            "Контакт разработчика не настроен.\n"
            "Добавьте SUPPORT_URL в .env (ссылка вида https://t.me/...)."
        )

    await safe_edit(msg, text, support_kb())
    await callback.answer()


@dp.callback_query(F.data == "menu:about")
async def menu_about(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    text = (
        "ℹ️ О нас\n"
        "Мы — небольшой учебный магазин, который помогает быстро прокачать навыки.\n"
        "Курсы короткие, практичные и подходят для старта в разработке."
    )
    await safe_edit(msg, text, back_to_menu_kb())
    await callback.answer()


# ---------- Каталог / карточка товара / покупка ----------
@dp.callback_query(F.data.startswith("course:"))
async def show_course(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    course_key = callback.data.split(":", 1)[1]
    course = COURSES.get(course_key)
    if not course:
        await callback.answer("Курс не найден.", show_alert=True)
        return

    title = course["title"]
    price = course["price"]

    # Покажем пользователю его баланс прямо в карточке (удобно)
    user_id = callback.from_user.id if callback.from_user else 0
    data = get_user_data(user_id)
    balance = data["balance"]

    text = (
        f"📘 {title}\n"
        f"💰 Цена: {price} ₽\n"
        f"💳 Ваш баланс: {balance} ₽\n\n"
        "Нажмите «Купить», чтобы оформить покупку."
    )

    await safe_edit(msg, text, course_card_kb(course_key))
    await callback.answer()


@dp.callback_query(F.data.startswith("buy:"))
async def buy_course(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    course_key = callback.data.split(":", 1)[1]
    course = COURSES.get(course_key)
    if not course:
        await callback.answer("Курс не найден.", show_alert=True)
        return

    user_id = callback.from_user.id if callback.from_user else 0
    data = get_user_data(user_id)

    title = course["title"]
    price = course["price"]
    balance = data["balance"]

    if balance < price:
        text = (
            f"❌ Недостаточно средств для покупки.\n\n"
            f"📘 {title}\n"
            f"💰 Цена: {price} ₽\n"
            f"💳 Ваш баланс: {balance} ₽\n\n"
            "Вернитесь в каталог и выберите другой курс или пополните баланс (в этой версии пополнения нет)."
        )
        await safe_edit(msg, text, purchased_kb())
        await callback.answer("Не хватает денег!", show_alert=True)
        return

    # Списание и запись покупки
    data["balance"] = balance - price
    data["purchases"].append(title)

    new_balance = data["balance"]
    text = (
        f"✅ «{title}» успешно куплен!\n"
        "Скоро вы его получите.\n\n"
        f"💳 Остаток баланса: {new_balance} ₽"
    )

    await safe_edit(msg, text, purchased_kb())
    await callback.answer("Покупка оформлена!")


# ---------- Назад ----------
@dp.callback_query(F.data == "back:catalog")
async def back_catalog(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    await safe_edit(msg, "Каталог курсов:\nВыберите курс:", catalog_inline_kb())
    await callback.answer()


@dp.callback_query(F.data == "back:menu")
async def back_menu(callback: types.CallbackQuery) -> None:
    msg = must_have_message(callback)
    if msg is None:
        await callback.answer("Не могу обновить сообщение.", show_alert=True)
        return

    await safe_edit(msg, menu_text(), main_menu_inline_kb())
    await callback.answer()


async def main() -> None:
    bot = Bot(token=TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
