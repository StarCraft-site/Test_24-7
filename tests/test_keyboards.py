from app.keyboards import music_volume_keyboard


def test_music_volume_keyboard_has_only_four_presets_and_back():
    rows = music_volume_keyboard().inline_keyboard
    labels = [[button.text for button in row] for row in rows]
    callbacks = [[button.callback_data for button in row] for row in rows]

    assert labels == [
        ["50%", "100%"],
        ["150%", "200%"],
        ["↩️ بازگشت به خلاصه"],
    ]
    assert callbacks == [
        ["music_volume_50", "music_volume_100"],
        ["music_volume_150", "music_volume_200"],
        ["music_volume_back"],
    ]
    assert all(button.text.isascii() for row in rows[:2] for button in row)


def test_inline_keyboard_buttons_have_varied_native_colors():
    from app.keyboards import confirm_keyboard, effect_keyboard, mode_keyboard, trim_confirm_keyboard

    assert [button.style for row in mode_keyboard().inline_keyboard for button in row] == [
        "primary", "success", "danger"
    ]
    assert [button.style for row in confirm_keyboard().inline_keyboard for button in row] == [
        "primary", "primary", "success", "danger"
    ]
    effects = effect_keyboard().inline_keyboard
    assert len(effects) == 8
    assert effects[-2][0].callback_data == "effect_none"
    assert effects[-1][0].callback_data == "effects_back"
    assert [row[0].callback_data for row in effects[:6]] == [
        "effect_midnight_blue", "effect_vintage_film", "effect_dreamy_blur",
        "effect_cinematic_teal", "effect_slow_shutter", "effect_bleach_bypass",
    ]
    assert [button.style for row in trim_confirm_keyboard().inline_keyboard for button in row] == [
        "success", "primary"
    ]
