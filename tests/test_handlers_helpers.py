from app.handlers import _project_complete


def test_project_is_complete_without_trim_fields():
    data = {"visual": "/tmp/visual.mp4", "audio": "/tmp/audio.mp3", "mode": "replace"}
    assert _project_complete(data) is True


def test_project_missing_audio_is_incomplete():
    data = {"visual": "/tmp/visual.mp4", "mode": "replace"}
    assert _project_complete(data) is False
