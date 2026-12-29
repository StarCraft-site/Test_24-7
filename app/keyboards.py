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


def trim_adjust_keyboard(start_ms: int, end_ms: int, active: str = "start"):
    return keyboard(
        [(f"▶ شروع: {start_ms/1000:.2f}s" + (" ✓" if active == "start" else ""), "trim_select_start"),
         (f"■ پایان: {end_ms/1000:.2f}s" + (" ✓" if active == "end" else ""), "trim_select_end")],
        [("-1s", "trim_minus_1000"), ("-0.1s", "trim_minus_100"),
         ("+0.1s", "trim_plus_100"), ("+1s", "trim_plus_1000")],
        [("ثبت بازه", "trim_confirm")],
        [("لغو پروژه", "cancel_project")],
    )


def confirm_keyboard():
    return keyboard(
        [("ساخت خروجی", "render"), ("لغو پروژه", "cancel_project")],
        [("ویرایش زمان برش", "edit_trim")],
    )
