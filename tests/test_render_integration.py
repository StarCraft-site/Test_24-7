import asyncio
import shutil
from pathlib import Path

import pytest

from app.media.commands import build_render_command
from app.media.models import RenderSettings
from app.media.probe import probe_media
from app.media.runner import run_ffmpeg


pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg integration tools are unavailable",
)


async def _make_media(folder: Path, visual_seconds: float, audio_seconds: float):
    visual = folder / "visual.mp4"
    audio = folder / "audio.m4a"
    commands = [
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
            "color=c=black:s=320x240:r=10", "-t", str(visual_seconds),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(visual),
        ],
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000", "-t", str(audio_seconds),
            "-c:a", "aac", str(audio),
        ],
    ]
    for command in commands:
        proc = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        _, error = await proc.communicate()
        assert proc.returncode == 0, error.decode(errors="replace")
    return visual, audio


@pytest.mark.parametrize(
    ("visual_seconds", "audio_seconds", "sync_mode", "expected_duration"),
    [
        (2.0, 1.0, "repeat_audio", 2.0),
        (1.0, 2.0, "repeat_visual", 2.0),
    ],
)
def test_ffmpeg_renders_both_repeat_policies(
    tmp_path, visual_seconds, audio_seconds, sync_mode, expected_duration
):
    async def scenario():
        visual, audio = await _make_media(tmp_path, visual_seconds, audio_seconds)
        visual_info = await probe_media(visual)
        audio_info = await probe_media(audio)
        output = tmp_path / "result.mp4"
        settings = RenderSettings(
            visual=visual, audio=audio, output=output, mode="replace",
            visual_is_gif=False, visual_duration_ms=visual_info.duration_ms,
            audio_duration_ms=audio_info.duration_ms, trim_start_ms=0,
            trim_end_ms=audio_info.duration_ms, sync_mode=sync_mode,
        )
        command = build_render_command(settings)
        await run_ffmpeg(
            command, duration_ms=round(expected_duration * 1000),
            stderr_path=tmp_path / "ffmpeg.log",
        )
        result = await probe_media(output)
        assert result.has_video is True
        assert result.has_audio is True
        assert abs(result.duration_ms - round(expected_duration * 1000)) <= 250

    asyncio.run(scenario())
