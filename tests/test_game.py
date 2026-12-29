"""تست‌های منطق بازی، دیتابیس و اتصال main."""

import os
import tempfile

from telebot_stub import FakeTeleBot, Message, Chat, User, CallbackQuery

from game import RPSGame, judge, fa
from store import Store

CHAT = 100
OWNER = 42
OTHER = 77


class FixedRng:
    """rng قطعی برای تست."""

    def __init__(self, seq):
        self.seq = list(seq)
        self.i = 0

    def choice(self, options):
        value = self.seq[self.i % len(self.seq)]
        self.i += 1
        return value


def make_game(tmpdir, rng_seq=("rock",)):
    bot = FakeTeleBot()
    store = Store(db_path=os.path.join(tmpdir, "bot.db"))
    game = RPSGame(bot, store, rng=FixedRng(rng_seq))
    return bot, store, game


def msg(text="/rps", uid=OWNER):
    return Message(1, Chat(CHAT), User(uid, "علی", "ali"), text)


def call_for(bot, message_id, data, uid=OWNER):
    m = Message(message_id, Chat(CHAT), User(0, "Bot"), "old text")
    return CallbackQuery("cb-%d-%s" % (message_id, data.replace(":", "-")),
                         data, m, User(uid, "علی", "ali"))


# ---------- منطق مقدم ----------

def t_judge_all_nine_combinations():
    expected = {
        ("rock", "rock"): "draw", ("rock", "paper"): "loss", ("rock", "scissors"): "win",
        ("paper", "rock"): "win", ("paper", "paper"): "draw", ("paper", "scissors"): "loss",
        ("scissors", "rock"): "loss", ("scissors", "paper"): "win", ("scissors", "scissors"): "draw",
    }
    for (u, b), r in expected.items():
        assert judge(u, b) == r, (u, b)


def t_fa_digits():
    assert fa(12) == "۱۲"
    assert fa("58%") == "۵۸٪"


# ---------- جریان بازی ----------

def t_start_menu_has_game_button():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp)
        game.start_menu(msg("/start"))
        assert len(bot.sent) == 1
        markup = bot.sent[0]["markup"]
        data = [b.callback_data for row in markup.keyboard for b in row]
        assert "rps:menu" in data and "rps:top" in data


def t_open_round_registers_state():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp)
        game.open_round(msg("/rps"))
        assert len(bot.sent) == 1
        mid = bot.sent[0]["message_id"]
        markup = bot.sent[0]["markup"]
        row0 = [b.callback_data for b in markup.keyboard[0]]
        assert row0 == ["rps:pick:rock", "rps:pick:paper", "rps:pick:scissors"]
        assert game.rounds[(CHAT, mid)] == OWNER
        assert game.sessions[(CHAT, mid)]["round"] == 1


def t_pick_full_flow_win():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp, rng_seq=("scissors",))  # سنگ قیچی را می‌زند
        game.open_round(msg("/rps"))
        mid = bot.sent[0]["message_id"]
        n_edits = len(bot.edits)

        game._route(call_for(bot, mid, "rps:pick:rock"))
        edit = bot.edits[-1]
        assert len(bot.edits) == n_edits + 1
        assert "🪨 سنگ" in edit["text"] and "✂️ قیچی" in edit["text"]
        assert "🎉" in edit["text"]
        # دکمه‌های انتخاب باید حذف شده باشند
        datas = [b.callback_data for row in edit["markup"].keyboard for b in row]
        assert "rps:pick:rock" not in datas
        row = store.get_player(OWNER)
        assert row[1] == 1 and row[3] == 0 and row[2] == 0  # wins=1, draws=0, losses=0
        assert game.sessions[(CHAT, mid)]["win"] == 1


def t_pick_loss_and_draw_flow():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp, rng_seq=("paper", "rock"))
        game.open_round(msg("/rps"))
        mid = bot.sent[0]["message_id"]
        game._route(call_for(bot, mid, "rps:pick:rock"))     # کاغذ ربات → باخت
        assert "😅" in bot.edits[-1]["text"]
        game._route(call_for(bot, mid, "rps:new"))
        assert "دور ۲" in bot.edits[-1]["text"]
        game._route(call_for(bot, mid, "rps:pick:rock"))     # سنگ ربات → مساوی
        row = store.get_player(OWNER)  # (name, wins, losses, draws, games, streak, best, last)
        assert row[1] == 0 and row[2] == 1 and row[3] == 1 and row[5] == 0  # یک باخت، یک مساوی، streak صفر
        # آمار جلسه درون متن نتیجه منعکس شده باشد
        assert "✅ ۰" in bot.edits[-1]["text"] and "❌ ۱" in bot.edits[-1]["text"]
        assert "🤝 ۱" in bot.edits[-1]["text"]


def t_double_pick_blocked():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp, rng_seq=("rock",))
        game.open_round(msg("/rps"))
        mid = bot.sent[0]["message_id"]
        game._route(call_for(bot, mid, "rps:pick:paper"))
        edits_after_first = len(bot.edits)
        wins_before = store.get_player(OWNER)[1]

        game._route(call_for(bot, mid, "rps:pick:scissors"))
        last_answer = bot.answers[-1]
        assert last_answer["show_alert"] is True and "تمام شده" in last_answer["text"]
        assert len(bot.edits) == edits_after_first          # ویرایش جدیدی نشده
        assert store.get_player(OWNER)[1] == wins_before    # آمار هم دوبرابر نشده


def t_foreign_user_cannot_pick_someone_elses_round():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp)
        game.open_round(msg("/rps"))
        mid = bot.sent[0]["message_id"]
        game._route(call_for(bot, mid, "rps:pick:rock", uid=OTHER))
        assert "متعلق به شما نیست" in bot.answers[-1]["text"]
        assert store.get_player(OTHER) is None              # آماری برای او ثبت نشده


def t_play_again_resets_round_but_keeps_session():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp, rng_seq=("scissors",))
        game.open_round(msg("/rps"))
        mid = bot.sent[0]["message_id"]
        game._route(call_for(bot, mid, "rps:pick:rock"))    # برد دور ۱
        game._route(call_for(bot, mid, "rps:new"))
        game._route(call_for(bot, mid, "rps:pick:paper"))   # کاغذ در برابر قیچی → باخت
        text = bot.edits[-1]["text"]
        row = store.get_player(OWNER)
        assert row[1] == 1 and row[2] == 1                  # یک برد یک باخت
        assert "دور ۲" in text


def t_stats_view():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp, rng_seq=("scissors", "rock"))
        game.open_round(msg("/rps"))
        mid = bot.sent[0]["message_id"]
        game._route(call_for(bot, mid, "rps:pick:rock"))    # برد
        game._route(call_for(bot, mid, "rps:new"))
        game._route(call_for(bot, mid, "rps:pick:rock"))    # مساوی
        game._route(call_for(bot, mid, "rps:stats"))
        text = bot.edits[-1]["text"]
        assert "آمار بازی شما" in text
        assert "🔥" in text and "درصد برد" in text
        assert "۵۰٪" in text                                # ۱ برد از ۲ دور


def t_top_view_ranking():
    with tempfile.TemporaryDirectory() as tmp:
        bot, store, game = make_game(tmp)
        store.record_round(OWNER, "علی", "ali", "rock", "scissors", "win")
        store.record_round(77, "سارا", "sara", "rock", "scissors", "win")
        store.record_round(77, "سارا", "sara", "paper", "rock", "win")
        game._route(call_for(bot, 1000, "rps:top"))
        text = bot.edits[-1]["text"]
        assert "🥇 سارا" in text and "🥈 علی" in text
        assert "مجموع بازیکنان" in text
