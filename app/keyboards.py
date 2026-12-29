from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def keyboard(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=data) for label, data in row]
        for row in rows
    ])


def audio_source_keyboard():
    return keyboard(
        [("🎵 فایل موسیقی", "source_audio"), ("🎬 استخراج صدا از ویدئوی دوم", "source_video")],
        [("لغو پروژه", "cancel_project")],
    )


def mode_keyboard():
    return keyboard(
        [("جایگزینی صدای ویدئو", "mode_replace"), ("میکس دو صدا", "mode_mix")],
        [("حفظ صدای اصلی", "mode_keep"), ("حذف صدای اصلی", "mode_mute")],
        [("لغو پروژه", "cancel_project")],
    )


def confirm_keyboard():
    return keyboard(
        [("ساخت خروجی", "render"), ("لغو پروژه", "cancel_project")],
        [("ویرایش زمان برش", "edit_trim")],
    )
