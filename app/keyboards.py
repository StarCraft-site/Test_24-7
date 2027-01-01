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
        [("🔊 تنظیم بلندی موسیقی", "music_volume_menu", "primary")],
        [("🚀 ساخت خروجی", "render", "success"), ("✖️ لغو پروژه", "cancel_project", "danger")],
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



def subtitle_choice_keyboard():
    return keyboard(
        [("✨ بله، زیرنویس فارسی بساز", "subtitle_yes", "success")],
        [("⏭ نه، فقط کلیپ بساز", "subtitle_no", "primary")],
    )


def subtitle_review_keyboard():
    return keyboard(
        [("✅ متن درسته؛ اعمالش کن", "subtitle_accept", "success")],
        [("✏️ می‌خوام متن رو اصلاح کنم", "subtitle_edit", "primary")],
    )

def subtitle_position_keyboard():
    return keyboard(
        [("خیلی بالا", "subtitle_pos_very_high", "primary")],
        [("بالا", "subtitle_pos_high", "primary")],
        [("وسط", "subtitle_pos_middle", "success")],
        [("پایین", "subtitle_pos_low", "primary")],
        [("خیلی پایین", "subtitle_pos_very_low", "primary")],
    )


def main_menu_keyboard():
    return keyboard(
        [("🎬 ساخت کلیپ", "menu_clip", "success")],
        [("🎵 جداسازی صدا", "menu_separate", "primary")],
    )


def separation_choice_keyboard():
    return keyboard(
        [("🎤 صدای خواننده (Vocal)", "separate_vocals", "success")],
        [("🎵 موسیقی بدون خواننده (Instrumental)", "separate_instrumental", "primary")],
        [("✖️ لغو", "cancel_project", "danger")],
    )
