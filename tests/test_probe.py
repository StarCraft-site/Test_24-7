import asyncio
import json
import os
from pathlib import Path

import pytest

from app.media.probe import probe_media


def fake_ffprobe(tmp_path: Path, payload: dict, monkeypatch):
    executable = tmp_path / "ffprobe"
    executable.write_text(
        "#!/usr/bin/env python3\nimport json\nprint(" +
        repr(json.dumps(payload)) + ")\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))


def test_probe_uses_stream_duration_ts_when_container_duration_is_zero(tmp_path, monkeypatch):
    fake_ffprobe(tmp_path, {
        "format": {"duration": "0", "format_name": "mov,mp4"},
        "streams": [{
            "codec_type": "video", "duration_ts": 167, "time_base": "1/100"
        }],
    }, monkeypatch)
    info = asyncio.run(probe_media(tmp_path / "sample.mp4"))
    assert info.duration_ms == 1670
    assert info.has_video is True
    assert info.has_audio is False


def test_probe_rejects_media_with_no_duration_information(tmp_path, monkeypatch):
    fake_ffprobe(tmp_path, {
        "format": {"duration": "0"},
        "streams": [{"codec_type": "audio"}],
    }, monkeypatch)
    with pytest.raises(ValueError, match="مدت فایل"):
        asyncio.run(probe_media(tmp_path / "empty.mp3"))
