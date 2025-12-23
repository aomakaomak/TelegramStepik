import asyncio
import os
from datetime import datetime, timezone
from typing import Any, Optional

import aiosqlite
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

load_dotenv()

TOKEN = os.getenv("TOKEN")
SUPPORT_URL = os.getenv("SUPPORT_URL")  # пример: https://t.me/your_username
DB_PATH = os.getenv("DB_PATH", "shop.db")
START_BALANCE = int(os.getenv("START_BALANCE", "5000"))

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


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def init_db(db: aiosqlite.Connection) -> None:
    # Улучшаем конкурентный доступ и надёжность
    await db.execute("PRAGMA journal_mode=WAL;")
    await db.execute("PRAGMA foreign_keys=ON;")

    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            full_name   TEXT NOT NULL,
            balance     INTEGER NOT NULL,
            created_at  TEXT NOT NULL
        );
        """
    )

    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS purchases (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            course_key   TEXT NOT NULL,
            course_title TEXT NOT NULL,
            price        INTEGER NOT NULL,
            purchased_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        """
    )

    await db.execute("CREATE INDEX IF NOT EXISTS idx_purchases_user_id ON purchases(user_id);")
    await db.commit()


async def ensure_user(db: aiosqlite.Connection, user: types.User) -> None:
    user_id = user.id
    full_name = user.full_name
    created_at = utc_now_iso()

    # INSERT OR IGNORE, чтобы не дублировать
    await db.execute(
        """
        INSERT OR IGNORE INTO users (user_id, full_name, balance, created_at)
        VALUES (?, ?, ?, ?);
        """,
        (user_id, full_name, START_BALANCE, created_at),
    )

    # Если пользователь уже был — обновим имя (на случай смены имени/фамилии)
    await db.execute(
        """
        UPDATE users
        SET full_name = ?
        WHERE user_id = ?;
        """,
        (full_name, user_id),
    )

    await db.commit()


async def get_user_balance(db: aiosqlite.Connection, user_id: int) -> int:
    async with db.execute("SELECT balance FROM users WHERE user_id = ?;", (user_id,)) as cur:
        row = await cur.fetchone()
    # На всякий случай (если вдруг user не создан)
    return int(row[0]) if row else START_BALANCE


async def get_user_profile(db: aiosqlite.Connection, user_id: int) -> tuple[Optional[str], int, list[tuple[str, int, str]]]:
    # Возвращаем: (full_name, balance, purchases_list)
    async with db.execute(
        "SELECT full_name, balance FROM users WHERE user_id = ?;",
        (user_id,),
    ) as cur:
        row = await cur.fetchone()

    if not row:
        return None, START_BALANCE, []

    full_name, balance = row[0], int(row[1])

    async with db.execute(
        """
        SELECT course_title, price, purchased_at
        FROM purchases
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 10;
        """,
        (user_id,),
    ) as cur:
        purchases = await cur.fetchall()

    # purchases: List[(title, price, purchased_at)]
    return full_name, balance, [(p[0], int(p[1]), p[2]) for p in purchases]


async def try_buy_course(
    db: aiosqlite.Connection,
    user_id: int,
    course_key: str,
    course_title: str,
    price: int,
) -> tuple[bool, int]:
    """
    Пытаемся купить курс атомарно:
    - проверяем баланс
    - если хватает: списываем и пишем покупку
    Возвращаем: (успех, новый_баланс_или_текущий)
    """
    await db.execute("BEGIN;")
    try:
        async with db.execute("SELECT balance FROM users WHERE user_id = ?;", (user_id,)) as cur:
            row = await cur.fetchone()

        if not row:
            # Если пользователя нет, создадим его со стартовым балансом и попробуем снова
            # (обычно ensure_user вызывается на /start, но делаем защиту)
            await db.execute(
                """
                INSERT OR IGNORE INTO users (user_id, full_name, balance, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (user_id, "Пользователь", START_BALANCE, utc_now_iso()),
            )
            async with db.execute("SELECT balance FROM users WHERE user_id = ?;", (user_id,)) as cur2:
                row = await cur2.fetchone()

        balance = int(row[0]) if row else START_BALANCE

        if balance < price:
            await db.execute("ROLLBACK;")
            return False, balance

        # Списываем
        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE user_id = ?;",
            (price, user_id),
        )
        # Записываем покупку
        await db.execute(
            """
            INSERT INTO purchases (user_id, course_key, course_title, price, purchased_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (user_id, course_key, course_title, price, utc_now_iso()),
        )

        await db.commit()

        # Узнаём новый баланс
        async with db.execute("SELECT balance FROM users WHERE user_id = ?;", (user_id,)) as cur3:
            row3 = await cur3.fetchone()
        new_balance = int(row3[0]) if row3 else (balance - price)

        return True, new_balance
    except Exception:
        await db.execute("ROLLBACK;")
        raise


async def safe_edit(message: types.Message, text: str, reply_markup: InlineKeyboardMarkup) -> None:
    """
    Иногда Telegram возвращает ошибку "message is not modified" при повторном нажатии.
    Это не критично — просто игнорируем.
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


def menu_text() -> str:
    return "Главное меню\n\nВыберите раздел:"


def must_have_message(callback: types.CallbackQuery) -> Optional[types.Message]:
    return callback.message


# ----------------- Хендлеры -----------------
@dp.message(CommandStart())
async def cmd_start(message: types.Message) -> None:
    # Создаём пользователя в БД (если нет)
    if message.from_user:
        db: aiosqlite.Connection = dp["db"]
        await ensure_user(db, message.from_user)

    await message.answer(
        "Привет! 👋\nЭто бот-магазин курсов.\n\nВыберите раздел:",
        reply_markup=main_menu_inline_kb(),
    )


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

    db: aiosqlite.Connection = dp["db"]
    if user:
        await ensure_user(db, user)

    full_name, balance, purchases = await get_user_profile(db, user_id)
    shown_name = full_name if full_name else (user.full_name if user else "Пользователь")

    if purchases:
        # последние 10
        purchases_lines = []
        for title, price, purchased_at in purchases:
            # ISO оставим как есть (UTC), чтобы не усложнять
            purchases_lines.append(f"• {title} — {price} ₽ ({purchased_at})")
        purchases_text = "\n".join(purchases_lines)
    else:
        purchases_text = "Покупок нет."

    text = (
        "👤 Профиль\n"
        f"Имя: {shown_name}\n"
        f"User ID: {user_id}\n"
        f"Баланс: {balance} ₽\n\n"
        "🧾 Последние покупки (до 10):\n"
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

    user = callback.from_user
    user_id = user.id if user else 0

    db: aiosqlite.Connection = dp["db"]
    if user:
        await ensure_user(db, user)

    title = course["title"]
    price = int(course["price"])
    balance = await get_user_balance(db, user_id)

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

    user = callback.from_user
    user_id = user.id if user else 0

    db: aiosqlite.Connection = dp["db"]
    if user:
        await ensure_user(db, user)

    title = course["title"]
    price = int(course["price"])

    ok, new_balance_or_current = await try_buy_course(db, user_id, course_key, title, price)

    if not ok:
        text = (
            "❌ Недостаточно средств для покупки.\n\n"
            f"📘 {title}\n"
            f"💰 Цена: {price} ₽\n"
            f"💳 Ваш баланс: {new_balance_or_current} ₽\n\n"
            "Вернитесь в каталог и выберите другой курс."
        )
        await safe_edit(msg, text, purchased_kb())
        await callback.answer("Не хватает денег!", show_alert=True)
        return

    text = (
        f"✅ «{title}» успешно куплен!\n"
        "Скоро вы его получите.\n\n"
        f"💳 Остаток баланса: {new_balance_or_current} ₽"
    )
    await safe_edit(msg, text, purchased_kb())
    await callback.answer("Покупка оформлена!")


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

    db = await aiosqlite.connect(DB_PATH)
    await init_db(db)

    # Кладём соединение в dp, чтобы хендлеры могли его брать
    dp["db"] = db

    try:
        await dp.start_polling(bot)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
