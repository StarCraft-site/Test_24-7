from app.handlers import _project_complete


def test_project_with_zero_trim_start_is_complete():
    data = {
        "visual": "/tmp/visual.mp4",
        "audio": "/tmp/audio.mp3",
        "trim_start_ms": 0,
        "trim_end_ms": 12500,
        "mode": "replace",
    }
    assert _project_complete(data) is True


def test_project_without_trim_end_is_incomplete():
    data = {
        "visual": "/tmp/visual.mp4",
        "audio": "/tmp/audio.mp3",
        "trim_start_ms": 0,
        "mode": "replace",
    }
    assert _project_complete(data) is False
