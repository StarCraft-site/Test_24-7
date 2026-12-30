from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def keyboard(*rows):
    inline_rows = []
    for row in rows:
        buttons = []
        for item in row:
            label, data, *style = item
            kwargs = {"text": label, "callback_data": data}
            if style:
                kwargs["style"] = style[0]
            buttons.append(InlineKeyboardButton(**kwargs))
        inline_rows.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=inline_rows)


def mode_keyboard():
    return keyboard(
        [("🔵 جایگزینی صدا", "mode_replace", "primary"), ("🟢 میکس دو صدا", "mode_mix", "success")],
        [("🔴 لغو پروژه", "cancel_project", "danger")],
    )


def confirm_keyboard():
    return keyboard(
        [("🎞 انتخاب افکت تصویر", "effects_menu", "primary")],
        [("🎚 تنظیم بلندی موسیقی", "music_volume_menu", "primary")],
        [("🚀 ساخت خروجی", "render", "success"), ("✖️ لغو پروژه", "cancel_project", "danger")],
    )


def effect_keyboard():
    return keyboard(
        [("🌙 Midnight Blue", "effect_midnight_blue", "primary")],
        [("📼 Vintage Film", "effect_vintage_film", "primary")],
        [("✨ Dreamy Blur", "effect_dreamy_blur", "primary")],
        [("🎬 Cinematic Teal & Dark", "effect_cinematic_teal", "primary")],
        [("〰️ Slow Shutter / Motion Blur", "effect_slow_shutter", "primary")],
        [("🎞 Bleach Bypass / Silver Screen", "effect_bleach_bypass", "primary")],
        [("🚫 هیچ‌کدام", "effect_none", "success")],
        [("🔙 بازگشت به خلاصه پروژه", "effects_back", "danger")],
    )


def music_volume_keyboard():
    return keyboard(
        [("50%", "music_volume_50", "primary"), ("100%", "music_volume_100", "success")],
        [("150%", "music_volume_150", "primary"), ("200%", "music_volume_200", "success")],
        [("↩️ بازگشت به خلاصه", "music_volume_back", "danger")],
    )


def trim_confirm_keyboard():
    return keyboard(
        [("✅ تأیید بازه زمانی", "trim_confirm", "success")],
        [("✏️ اصلاح بازه زمانی", "trim_edit_range", "primary")],
    )
