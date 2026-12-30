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
        [("جایگزینی صدا", "mode_replace"), ("میکس دو صدا", "mode_mix")],
        [("لغو پروژه", "cancel_project")],
    )


def confirm_keyboard():
    return keyboard(
        [("🎚 تنظیم بلندی موسیقی", "music_volume_menu")],
        [("ساخت خروجی", "render"), ("لغو پروژه", "cancel_project")],
    )


def music_volume_keyboard():
    return keyboard(
        [("−5%", "music_volume_down"), ("+5%", "music_volume_up")],
        [("50%", "music_volume_50"), ("75%", "music_volume_75"), ("100%", "music_volume_100")],
        [("125%", "music_volume_125"), ("۱50%", "music_volume_150"), ("200%", "music_volume_200")],
        [("بازگشت به خلاصه", "music_volume_back")],
    )


def trim_confirm_keyboard():
    return keyboard(
        [("تأیید بازه زمانی", "trim_confirm")],
        [("اصلاح زمان شروع", "trim_edit_start"), ("اصلاح زمان پایان", "trim_edit_end")],
    )
