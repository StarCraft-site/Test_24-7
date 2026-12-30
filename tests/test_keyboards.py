from app.keyboards import music_volume_keyboard


def test_music_volume_keyboard_has_only_four_presets_and_back():
    rows = music_volume_keyboard().inline_keyboard
    labels = [[button.text for button in row] for row in rows]
    callbacks = [[button.callback_data for button in row] for row in rows]

    assert labels == [
        ["50%", "100%"],
        ["150%", "200%"],
        ["بازگشت به خلاصه"],
    ]
    assert callbacks == [
        ["music_volume_50", "music_volume_100"],
        ["music_volume_150", "music_volume_200"],
        ["music_volume_back"],
    ]
    assert all(button.text.isascii() for row in rows[:2] for button in row)
