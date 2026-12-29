import os
import signal

import telebot

from game import RPSGame
from state_sync import StateSync
from store import Store

TOKEN = os.environ["BOT_TOKEN"]

bot = telebot.TeleBot(TOKEN)
store = Store()
sync = StateSync(db_source=store.db_path)

# --- نقش‌گیری: اگر زنجیرهٔ فعال دیگری زنده است، این نسخه یدکی گرم می‌ماند ---
sync.acquire_role()
sync.pull()
sync.push()  # نبض اولیه بلافاصله پس از شروع؛ شکاف تعویض نسل زنجیره را می‌بندد

try:
    store.prune_rounds(keep_days=30)
except Exception as exc:
    print("⚠️ prune failed: %s" % exc)

game = RPSGame(bot, store)


@bot.message_handler(commands=["start"])
def start(message):
    game.start_menu(message)


@bot.message_handler(commands=["rps", "game", "بازی"])
def play(message):
    game.open_round(message)


game.register_callbacks()


def _save_and_exit(signum, frame):
    print("🛑 سیگنال خروج — ذخیرهٔ نهایی state...")
    try:
        if sync.is_active:
            sync.push()
    finally:
        os._exit(0)


signal.signal(signal.SIGTERM, _save_and_exit)
signal.signal(signal.SIGINT, _save_and_exit)

sync.start_periodic_push()

print("Bot is running...")

bot.infinity_polling(
    timeout=30,
    long_polling_timeout=30
)
