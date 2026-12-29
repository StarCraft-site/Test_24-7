import os
import telebot

TOKEN = os.environ["9104231472:AAFLG9h22Jem7zq9kfh0T2w6sdLz5ATi8Us"]

bot = telebot.TeleBot(TOKEN)

@bot.message_handler(commands=["start"])
def start(message):
    bot.reply_to(message, "ربات با موفقیت فعال شد!")

print("Bot is running...")

bot.infinity_polling(
    timeout=30,
    long_polling_timeout=30
)
