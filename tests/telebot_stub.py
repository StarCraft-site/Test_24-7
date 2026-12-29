"""شبیه‌ساز سبک کتابخانهٔ telebot برای تست آفلاین (بدون اتصال به تلگرام)."""

import sys
import types


class InlineKeyboardMarkup:
    def __init__(self, row_width=3):
        self.row_width = row_width
        self.keyboard = []

    def add(self, *args, row_width=None):
        w = row_width or self.row_width
        for i in range(0, len(args), w):
            self.keyboard.append(list(args[i:i + w]))
        return self

    def row(self, *args):
        self.keyboard.append(list(args))
        return self


class InlineKeyboardButton:
    def __init__(self, text, callback_data=None, url=None):
        self.text = text
        self.callback_data = callback_data
        self.url = url


class Chat:
    def __init__(self, cid):
        self.id = cid


class User:
    def __init__(self, uid, first_name="Test", username=None):
        self.id = uid
        self.first_name = first_name
        self.username = username


class Message:
    def __init__(self, message_id, chat, from_user, text):
        self.message_id = message_id
        self.chat = chat
        self.from_user = from_user
        self.text = text
        self.content_type = "text"


class CallbackQuery:
    def __init__(self, cid, data, message, from_user):
        self.id = cid
        self.data = data
        self.message = message
        self.from_user = from_user


class FakeTeleBot:
    def __init__(self, token=None):
        self.token = token
        self._message_handlers = []
        self._callback_handlers = []
        self.sent = []
        self.edits = []
        self.answers = []
        self.polled = False
        self._next_id = 1000
        self.messages = {}  # (chat_id, message_id) -> {"text": ..., "markup": ...}

    # --- decorator API (مطابق telebot واقعی) ---

    def message_handler(self, commands=None, func=None, **kwargs):
        def deco(fn):
            self._message_handlers.append({"commands": commands, "func": func, "fn": fn})
            return fn
        return deco

    def callback_query_handler(self, func=None, **kwargs):
        def deco(fn):
            self._callback_handlers.append({"func": func, "fn": fn})
            return fn
        return deco

    # --- API ارسال/ویرایش ---

    def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        mid = self._next_id
        self._next_id += 1
        self.messages[(chat_id, mid)] = {"text": text, "markup": reply_markup}
        msg = Message(mid, Chat(chat_id), User(0, "Bot"), text)
        self.sent.append({
            "chat_id": chat_id, "text": text,
            "markup": reply_markup, "message_id": mid,
        })
        return msg

    def edit_message_text(self, text, chat_id=None, message_id=None,
                          reply_markup=None, **kwargs):
        key = (chat_id, message_id)
        if key in self.messages:
            self.messages[key]["text"] = text
            self.messages[key]["markup"] = reply_markup
        self.edits.append({
            "text": text, "chat_id": chat_id,
            "message_id": message_id, "markup": reply_markup,
        })
        return True

    def answer_callback_query(self, callback_query_id, text=None,
                              show_alert=False, **kwargs):
        self.answers.append({
            "id": callback_query_id, "text": text, "show_alert": show_alert,
        })

    def infinity_polling(self, *args, **kwargs):
        self.polled = True

    # --- کمک‌کننده‌های تست ---

    def dispatch_message(self, message):
        for h in self._message_handlers:
            if h["commands"] is not None:
                cmd = (message.text or "").split()[0].split("@")[0][1:]
                if message.content_type == "text" and cmd in h["commands"]:
                    return h["fn"](message)
            else:
                if h["func"] is None or h["func"](message):
                    return h["fn"](message)

    def dispatch_callback(self, call):
        for h in self._callback_handlers:
            if h["func"] is None or h["func"](call):
                return h["fn"](call)

    def sent_by_id(self, message_id):
        for s in self.sent:
            if s["message_id"] == message_id:
                return s
        return None


def install():
    """تزریق ماژول جعلی telebot به sys.modules (پیش از import game/main)."""
    telebot_mod = types.ModuleType("telebot")
    types_mod = types.ModuleType("telebot.types")
    telebot_mod.TeleBot = FakeTeleBot
    telebot_mod.types = types_mod
    types_mod.InlineKeyboardMarkup = InlineKeyboardMarkup
    types_mod.InlineKeyboardButton = InlineKeyboardButton
    sys.modules["telebot"] = telebot_mod
    sys.modules["telebot.types"] = types_mod
    return telebot_mod
