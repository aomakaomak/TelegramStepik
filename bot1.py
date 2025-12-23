import asyncio
import os

from aiogram import Dispatcher, types, Bot, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup

from dotenv import load_dotenv

load_dotenv()

dp = Dispatcher()

token = os.getenv('TOKEN')

@dp.message(Command('help'))
@dp.message(Command('start', 'start1'))
async def hello(message: types.Message):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [types.KeyboardButton(text='Тест'), types.KeyboardButton(text='Тест 2')],
        [types.KeyboardButton(text='Тест 3'), types.KeyboardButton(text='Тест 4')]
    ])
    await message.answer('answer', reply_markup=kb)
    # await message.reply('reply')
    # await message.answer('Подождите, пожалуйста, я думаю...')
    # await asyncio.sleep(3)
    # await message.send_copy(message.from_user.id)

@dp.message(F.text == 'Меню')
async def menu(message: types.Message):
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text='тест', callback_data='test')]
    ])
    await message.answer('Ответ на меню', reply_markup=kb)

@dp.callback_query(F.data == 'test')
async def call_back(query: types.CallbackQuery):
    await query.answer('текст', show_alert=True)


async def main():

    bot = Bot(token=token)
    await dp.start_polling(bot)


if __name__ == '__main__':
    asyncio.run(main())