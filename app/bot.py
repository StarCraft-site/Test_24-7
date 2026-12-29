from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode


def create_bot(token: str):
    bot = Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    return bot, Dispatcher()
