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


def test_animated_telegram_sticker_is_recognized_as_tgs():
    sticker = SimpleNamespace(
        file_id="animated-id", file_size=789, is_video=False, is_animated=True,
        mime_type=None,
    )
    message = SimpleNamespace(
        sticker=sticker, video=None, animation=None, audio=None, voice=None,
        video_note=None, document=None,
    )
    file_id, name, suffix, _, _ = _file_info(message)
    assert (file_id, name, suffix) == ("animated-id", "animated_sticker.tgs", ".tgs")


def test_video_telegram_sticker_is_recognized_as_webm():
    sticker = SimpleNamespace(
        file_id="video-sticker-id", file_size=987, is_video=True, is_animated=False,
        mime_type="video/webm",
    )
    message = SimpleNamespace(
        sticker=sticker, video=None, animation=None, audio=None, voice=None,
        video_note=None, document=None,
    )
    file_id, name, suffix, _, _ = _file_info(message)
    assert (file_id, name, suffix) == ("video-sticker-id", "video_sticker.webm", ".webm")


def test_static_sticker_transparency_is_composited_on_white_background(tmp_path):
    from PIL import Image
    from app.handlers import _convert_static_sticker_to_png

    source = tmp_path / "sticker.webp"
    destination = tmp_path / "sticker.png"
    Image.new("RGBA", (2, 2), (255, 0, 0, 0)).save(source, format="WEBP")
    _convert_static_sticker_to_png(source, destination)
    with Image.open(destination) as result:
        assert result.mode == "RGB"
        assert result.getpixel((0, 0)) == (255, 255, 255)
