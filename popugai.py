import asyncio
import os

from aiogram import Bot, Dispatcher, types
from dotenv import load_dotenv

load_dotenv()

dp = Dispatcher()


@dp.message()
async def echo_handler(message: types.Message) -> None:
    await message.send_copy(chat_id=message.chat.id)


async def main() -> None:
    token = os.getenv('TOKEN')
    bot = Bot(token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())