import asyncio
import os

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

load_dotenv()

TOKEN = os.getenv("TOKEN")
SUPPORT_URL = os.getenv("SUPPORT_URL")  # например: https://t.me/your_username

if not TOKEN:
    raise RuntimeError("Переменная окружения TOKEN не задана (проверьте .env или окружение).")

dp = Dispatcher()

# Импровизированные товары
COURSES = {
    "python": {"title": "Курс по Python", "price": 1990},
    "aiogram": {"title": "Курс по Aiogram", "price": 2490},
    "telebot": {"title": "Курс по Telebot", "price": 1790},
    "django": {"title": "Курс по Django", "price": 2990},
}

# Импровизированный баланс
FAKE_BALANCE = 5000


def main_menu_kb() -> ReplyKeyboardMarkup:
    # 4 кнопки вертикально: 1 сверху, 2 посередине, 1 снизу
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="каталог")],
            [KeyboardButton(text="профиль")],
            [KeyboardButton(text="тех. поддержка")],
            [KeyboardButton(text="о нас")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите раздел",
    )


def catalog_inline_kb() -> InlineKeyboardMarkup:
    # 4 инлайн-кнопки: 2 в ряд
    kb = InlineKeyboardBuilder()
    kb.button(text="Курс по Python", callback_data="course:python")
    kb.button(text="Курс по Aiogram", callback_data="course:aiogram")
    kb.button(text="Курс по Telebot", callback_data="course:telebot")
    kb.button(text="Курс по Django", callback_data="course:django")
    kb.adjust(2)  # по 2 кнопки в строке
    return kb.as_markup()


def buy_inline_kb(course_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Купить", callback_data=f"buy:{course_key}")],
            [InlineKeyboardButton(text="Назад в каталог", callback_data="back:catalog")],
            [InlineKeyboardButton(text="В меню", callback_data="back:menu")],
        ]
    )


def back_to_menu_inline_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Назад в меню", callback_data="back:menu")]]
    )


def support_inline_kb() -> InlineKeyboardMarkup:
    if SUPPORT_URL:
        return InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Написать в поддержку", url=SUPPORT_URL)]]
        )
    # Если SUPPORT_URL не задан — возвращаем кнопку назад, чтобы UX не ломался
    return back_to_menu_inline_kb()


@dp.message(CommandStart())
async def cmd_start(message: types.Message) -> None:
    text = (
        "Привет! 👋\n"
        "Это бот-магазин курсов.\n"
        "Выберите раздел кнопками ниже:"
    )
    await message.answer(text, reply_markup=main_menu_kb())


@dp.message(F.text.casefold() == "каталог")
async def show_catalog(message: types.Message) -> None:
    await message.answer("Каталог курсов:", reply_markup=catalog_inline_kb())


@dp.callback_query(F.data.startswith("course:"))
async def show_course_card(callback: types.CallbackQuery) -> None:
    course_key = callback.data.split(":", 1)[1]
    course = COURSES.get(course_key)

    if not course:
        await callback.answer("Курс не найден.", show_alert=True)
        return

    title = course["title"]
    price = course["price"]

    text = f"📘 {title}\n💰 Цена: {price} ₽\n\nНажмите «Купить», чтобы оформить покупку."
    await callback.message.answer(text, reply_markup=buy_inline_kb(course_key))
    await callback.answer()


@dp.callback_query(F.data.startswith("buy:"))
async def buy_course(callback: types.CallbackQuery) -> None:
    course_key = callback.data.split(":", 1)[1]
    course = COURSES.get(course_key)

    if not course:
        await callback.answer("Курс не найден.", show_alert=True)
        return

    title = course["title"]
    await callback.message.answer(f"✅ «{title}» успешно куплен! Скоро вы его получите.")
    await callback.answer("Покупка оформлена!")


@dp.callback_query(F.data == "back:catalog")
async def back_to_catalog(callback: types.CallbackQuery) -> None:
    await callback.message.answer("Каталог курсов:", reply_markup=catalog_inline_kb())
    await callback.answer()


@dp.message(F.text.casefold() == "профиль")
async def show_profile(message: types.Message) -> None:
    user = message.from_user
    full_name = user.full_name if user else "Пользователь"
    user_id = user.id if user else 0

    text = (
        "👤 Профиль\n"
        f"Имя: {full_name}\n"
        f"User ID: {user_id}\n"
        f"Баланс: {FAKE_BALANCE} ₽"
    )
    await message.answer(text, reply_markup=back_to_menu_inline_kb())


@dp.message(F.text.casefold() == "тех. поддержка")
async def tech_support(message: types.Message) -> None:
    if SUPPORT_URL:
        await message.answer("Связь с тех. поддержкой:", reply_markup=support_inline_kb())
    else:
        await message.answer(
            "Контакт поддержки пока не настроен администратором.\n"
            "Укажите SUPPORT_URL в окружении (ссылка вида https://t.me/...).",
            reply_markup=back_to_menu_inline_kb(),
        )


@dp.message(F.text.casefold() == "о нас")
async def about_us(message: types.Message) -> None:
    text = (
        "ℹ️ О нас\n"
        "Мы — небольшой учебный магазин, который помогает быстро прокачать навыки.\n"
        "Курсы короткие, практичные и подходят для старта в разработке."
    )
    await message.answer(text, reply_markup=back_to_menu_inline_kb())


@dp.callback_query(F.data == "back:menu")
async def back_to_menu(callback: types.CallbackQuery) -> None:
    await callback.message.answer("Главное меню:", reply_markup=main_menu_kb())
    await callback.answer()


async def main() -> None:
    bot = Bot(TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
