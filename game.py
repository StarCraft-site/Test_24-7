"""🎮 بازی سنگ، کاغذ، قیچی — بازیکن انسانی در برابر هوش مصنوعی ربات.

این ماژول کاملاً مستقل است:
  - همهٔ callback ها با پیشوند rps: هستند و با بخش‌های دیگر ربات تداخل ندارند.
  - آمار در Store (SQLite) ذخیره می‌شود.
  - جلوگیری از انتخاب چندباره در یک دور: قفل در حافظه + حذف دکمه‌ها پس از انتخاب.
"""

import random
import time

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

CHOICES = {
    "rock": "🪨 سنگ",
    "paper": "📄 کاغذ",
    "scissors": "✂️ قیچی",
}
CHOICE_ORDER = ["rock", "paper", "scissors"]
BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}

FA_DIGITS = str.maketrans("0123456789%", "۰۱۲۳۴۵۶۷۸۹٪")
MEDALS = ["🥇", "🥈", "🥉"]


def fa(value):
    """تبدیل ارقام لاتین به فارسی."""
    return str(value).translate(FA_DIGITS)


def judge(user_choice, bot_choice):
    """نتیجه از دید بازیکن: 'win' | 'loss' | 'draw'."""
    if user_choice == bot_choice:
        return "draw"
    return "win" if BEATS[user_choice] == bot_choice else "loss"


def _ago(ts):
    diff = int(time.time() - (ts or 0))
    if diff < 60:
        return "لحظه‌ای پیش"
    if diff < 3600:
        return "%s دقیقه پیش" % fa(diff // 60)
    if diff < 86400:
        return "%s ساعت پیش" % fa(diff // 3600)
    return "%s روز پیش" % fa(diff // 86400)


class RPSGame:
    def __init__(self, bot, store, rng=random):
        self.bot = bot
        self.store = store
        self.rng = rng

        self.rounds = {}    # (chat_id, message_id) -> user_id شروع‌کنندهٔ بازی
        self.finished = set()  # دورهای تمام‌شده (قفل ضد انتخاب دوم)
        self.sessions = {}  # (chat_id, message_id) -> آمار همین جلسهٔ بازی

    # ---------------- کیبوردها ----------------

    def _pick_keyboard(self):
        markup = InlineKeyboardMarkup()
        markup.add(
            *[InlineKeyboardButton(CHOICES[c], callback_data="rps:pick:%s" % c)
              for c in CHOICE_ORDER]
        )
        return markup

    def _result_keyboard(self):
        markup = InlineKeyboardMarkup()
        markup.add(
            InlineKeyboardButton("🔄 بازی مجدد", callback_data="rps:new"),
            InlineKeyboardButton("📊 آمار من", callback_data="rps:stats"),
        )
        markup.add(
            InlineKeyboardButton("🏆 برترین‌ها", callback_data="rps:top"),
        )
        return markup

    def _menu_keyboard(self):
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🎮 سنگ، کاغذ، قیچی", callback_data="rps:menu"))
        markup.add(InlineKeyboardButton("🏆 برترین‌ها", callback_data="rps:top"))
        return markup

    def _back_keyboard(self):
        markup = InlineKeyboardMarkup()
        markup.add(
            InlineKeyboardButton("🎮 بازی جدید", callback_data="rps:menu"),
            InlineKeyboardButton("🏆 برترین‌ها", callback_data="rps:top"),
        )
        return markup

    # ---------------- ورودی‌های اصلی ----------------

    def start_menu(self, message):
        """پاسخ به /start — منوی ربات با دکمهٔ بازی."""
        text = (
            "✅ ربات با موفقیت فعال شد!\n\n"
            "🎮 بازی «سنگ، کاغذ، قیچی» آماده است!\n"
            "برای شروع، دکمهٔ زیر را بزنید یا دستور /rps را ارسال کنید."
        )
        self.bot.send_message(message.chat.id, text, reply_markup=self._menu_keyboard())

    def open_round(self, message):
        """شروع یک بازی جدید با دستور /rps."""
        self._start_round_for(message.chat.id, message.from_user.id)

    def register_callbacks(self):
        @self.bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("rps:"))
        def _handler(call):
            self._route(call)

    # ---------------- منطق داخلی ----------------

    def _start_round_for(self, chat_id, user_id):
        text = (
            "🎮 بازی سنگ، کاغذ، قیچی\n"
            "🤖 حریف شما ربات است — دور ۱\n\n"
            "یکی را انتخاب کنید:"
        )
        sent = self.bot.send_message(chat_id, text, reply_markup=self._pick_keyboard())
        key = (chat_id, sent.message_id)
        self.rounds[key] = user_id
        self.sessions[key] = {"round": 1, "win": 0, "loss": 0, "draw": 0}
        self.finished.discard(key)

    def _route(self, call):
        data = call.data
        try:
            if data == "rps:menu":
                self._start_round_for(call.message.chat.id, call.from_user.id)
                self.bot.answer_callback_query(call.id)
            elif data == "rps:new":
                self._restart_round(call)
            elif data.startswith("rps:pick:"):
                self._pick(call)
            elif data == "rps:stats":
                self._show_stats(call)
            elif data == "rps:top":
                self._show_top(call)
            else:
                self.bot.answer_callback_query(call.id)
        except Exception as exc:  # هرگز اجازه نمی‌دهیم خطای بازی، ربات را بیندازد
            print("⚠️ خطا در بازی سنگ کاغذ قیچی: %s" % exc)
            try:
                self.bot.answer_callback_query(
                    call.id, "⚠️ خطایی رخ داد؛ دوباره تلاش کنید.", show_alert=True
                )
            except Exception:
                pass

    def _restart_round(self, call):
        key = (call.message.chat.id, call.message.message_id)
        opener = self.rounds.get(key)
        if opener is None:
            self.bot.answer_callback_query(
                call.id, "⚠️ این بازی معتبر نیست؛ با /rps بازی جدید شروع کنید.",
                show_alert=True,
            )
            return
        if call.from_user.id != opener:
            self.bot.answer_callback_query(
                call.id, "🎮 این بازی متعلق به شما نیست! با /rps بازی خودتان را شروع کنید.",
                show_alert=True,
            )
            return
        session = self.sessions.setdefault(
            key, {"round": 0, "win": 0, "loss": 0, "draw": 0}
        )
        session["round"] += 1
        self.finished.discard(key)
        text = (
            "🎮 بازی سنگ، کاغذ، قیچی\n"
            "🤖 حریف شما ربات است — دور %s\n\n"
            "یکی را انتخاب کنید:" % fa(session["round"])
        )
        self.bot.edit_message_text(
            text, call.message.chat.id, call.message.message_id,
            reply_markup=self._pick_keyboard(),
        )
        self.bot.answer_callback_query(call.id)

    def _pick(self, call):
        chat_id = call.message.chat.id
        message_id = call.message.message_id
        key = (chat_id, message_id)

        opener = self.rounds.get(key)
        if opener is None:
            self.bot.answer_callback_query(
                call.id, "⚠️ این بازی معتبر نیست؛ با /rps بازی جدید شروع کنید.",
                show_alert=True,
            )
            return
        if call.from_user.id != opener:
            self.bot.answer_callback_query(
                call.id, "🎮 این بازی متعلق به شما نیست! با /rps بازی خودتان را شروع کنید.",
                show_alert=True,
            )
            return
        if key in self.finished:
            # جلوگیری از ثبت چندباره انتخاب در یک دور
            self.bot.answer_callback_query(
                call.id, "⏳ این دور تمام شده است؛ «بازی مجدد» را بزنید.",
                show_alert=True,
            )
            return

        user_choice = call.data.split(":", 2)[2]
        if user_choice not in CHOICES:
            self.bot.answer_callback_query(call.id, "⚠️ انتخاب نامعتبر.", show_alert=True)
            return

        # قفل فوری: از این لحظه کلیک دوباره روی همین دور بی‌اثر است
        self.finished.add(key)

        bot_choice = self.rng.choice(CHOICE_ORDER)
        result = judge(user_choice, bot_choice)

        session = self.sessions.setdefault(
            key, {"round": 1, "win": 0, "loss": 0, "draw": 0}
        )
        session[result] += 1

        user = call.from_user
        stats = None
        try:
            stats = self.store.record_round(
                user.id, user.first_name, user.username, user_choice, bot_choice, result
            )
        except Exception as exc:
            print("⚠️ خطا در ذخیرهٔ آمار: %s" % exc)

        verdict = {
            "win": "🎉 آفرین! شما بردید",
            "loss": "😅 این دور را ربات برد",
            "draw": "🤝 مساوی شد",
        }[result]

        streak_line = ""
        if result == "win" and stats and stats[4] >= 2:
            streak_line = "\n🔥 برد متوالی: %s" % fa(stats[4])

        text = (
            "🎮 دور %s\n\n"
            "🧑 شما: %s\n"
            "🤖 ربات: %s\n\n"
            "%s%s\n\n"
            "📈 این جلسه: ✅ %s | ❌ %s | 🤝 %s"
        ) % (
            fa(session["round"]),
            CHOICES[user_choice],
            CHOICES[bot_choice],
            verdict,
            streak_line,
            fa(session["win"]),
            fa(session["loss"]),
            fa(session["draw"]),
        )

        self.bot.edit_message_text(
            text, chat_id, message_id, reply_markup=self._result_keyboard()
        )
        self.bot.answer_callback_query(
            call.id, {"win": "🎉 بردید!", "loss": "😅 باختید", "draw": "🤝 مساوی"}[result]
        )

    def _show_stats(self, call):
        player = self.store.get_player(call.from_user.id)
        if player is None:
            text = (
                "📊 آمار بازی شما\n\n"
                "هنوز بازی‌ای ثبت نکرده‌اید — اولین دورتان را بازی کنید! 🎮"
            )
        else:
            name, wins, losses, draws, games, streak, best, last_played = player
            rate = int(wins * 100 / games) if games else 0
            text = (
                "📊 آمار بازی شما\n\n"
                "🎮 کل دورها: %s\n"
                "✅ برد: %s   ❌ باخت: %s   🤝 مساوی: %s\n"
                "📈 درصد برد: %s٪\n"
                "🔥 بهترین برد متوالی: %s\n"
                "🕐 آخرین بازی: %s"
            ) % (fa(games), fa(wins), fa(losses), fa(draws), fa(rate), fa(best), _ago(last_played))
        self.bot.edit_message_text(
            text, call.message.chat.id, call.message.message_id,
            reply_markup=self._back_keyboard(),
        )
        self.bot.answer_callback_query(call.id)

    def _show_top(self, call):
        rows = self.store.leaderboard(10)
        if not rows:
            text = (
                "🏆 برترین بازیکنان\n\n"
                "هنوز بازیکنی ثبت نشده است — اولین نفر باشید! 🎮"
            )
        else:
            lines = ["🏆 برترین بازیکنان", ""]
            for i, (name, wins, losses, draws) in enumerate(rows):
                played = wins + losses + draws
                rate = int(wins * 100 / played) if played else 0
                rank = MEDALS[i] if i < len(MEDALS) else "%s." % fa(i + 1)
                lines.append(
                    "%s %s — ✅ %s برد (📈 %s٪)" % (rank, name, fa(wins), fa(rate))
                )
            lines.append("")
            lines.append("👥 مجموع بازیکنان: %s" % fa(self.store.total_players()))
            text = "\n".join(lines)
        self.bot.edit_message_text(
            text, call.message.chat.id, call.message.message_id,
            reply_markup=self._back_keyboard(),
        )
        self.bot.answer_callback_query(call.id)
