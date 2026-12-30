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
        [("🔊 افکت صوتی", "rain_audio_menu"), ("🌧 افکت بصری", "rain_visual_menu")],
        [("ساخت خروجی", "render"), ("لغو پروژه", "cancel_project")],
    )


def trim_confirm_keyboard():
    return keyboard(
        [("تأیید بازه زمانی", "trim_confirm")],
        [("اصلاح زمان شروع", "trim_edit_start"), ("اصلاح زمان پایان", "trim_edit_end")],
    )


def rain_audio_keyboard():
    return keyboard(
        [("خاموش", "rain_audio_off")],
        [("باران ملایم", "rain_audio_soft"), ("باران معمولی", "rain_audio_normal")],
        [("باران شدید", "rain_audio_heavy"), ("باران سیل‌آسا", "rain_audio_torrential")],
        [("باران روی سقف", "rain_audio_roof"), ("باران و رعدوبرق", "rain_audio_thunder")],
        [("بازگشت به خلاصه", "rain_back")],
    )


def rain_visual_keyboard():
    return keyboard(
        [("خاموش", "rain_visual_off")],
        [("باران ملایم", "rain_visual_soft"), ("باران معمولی", "rain_visual_normal")],
        [("باران شدید", "rain_visual_heavy"), ("باران سیل‌آسا", "rain_visual_torrential")],
        [("باران سینمایی", "rain_visual_cinematic")],
        [("بازگشت به خلاصه", "rain_back")],
    )


def rain_intensity_keyboard(kind: str):
    return keyboard(
        [("شدت ۱", f"rain_{kind}_intensity_1"), ("شدت ۲", f"rain_{kind}_intensity_2"),
         ("شدت ۳", f"rain_{kind}_intensity_3")],
        [("شدت ۴", f"rain_{kind}_intensity_4"), ("شدت ۵", f"rain_{kind}_intensity_5")],
        [("بازگشت به خلاصه", "rain_back")],
    )
