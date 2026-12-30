from app.handlers import _project_complete


def test_project_is_complete_without_trim_fields():
    data = {"visual": "/tmp/visual.mp4", "audio": "/tmp/audio.mp3", "mode": "replace"}
    assert _project_complete(data) is True


def test_project_missing_audio_is_incomplete():
    data = {"visual": "/tmp/visual.mp4", "mode": "replace"}
    assert _project_complete(data) is False


from types import SimpleNamespace

from app.handlers import _file_info


def test_telegram_voice_message_is_recognized_as_ogg_audio():
    voice = SimpleNamespace(file_id="voice-id", mime_type="audio/ogg", file_size=123)
    message = SimpleNamespace(
        sticker=None, video=None, animation=None, audio=None, voice=voice,
        video_note=None, document=None,
    )
    file_id, name, suffix, size, mime = _file_info(message)
    assert (file_id, name, suffix, size, mime) == (
        "voice-id", "voice.ogg", ".ogg", 123, "audio/ogg"
    )


def test_static_telegram_sticker_is_recognized_as_webp():
    sticker = SimpleNamespace(
        file_id="sticker-id", file_size=456, is_video=False, is_animated=False,
        mime_type=None,
    )
    message = SimpleNamespace(
        sticker=sticker, video=None, animation=None, audio=None, voice=None,
        video_note=None, document=None,
    )
    file_id, name, suffix, size, _ = _file_info(message)
    assert (file_id, name, suffix, size) == (
        "sticker-id", "static_sticker.webp", ".webp", 456
    )
