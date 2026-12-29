import asyncio
import shutil
from pathlib import Path

import pytest

from app.media.commands import build_render_command
from app.media.models import RenderSettings
from app.media.probe import probe_media
from app.media.runner import run_ffmpeg
from app.handlers import _extract_audio


pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg integration tools are unavailable",
)


async def _run(command):
    proc = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    _, error = await proc.communicate()
    assert proc.returncode == 0, error.decode(errors="replace")


async def _make_media(folder: Path, visual_seconds: float, audio_seconds: float):
    visual = folder / "visual.mp4"
    audio = folder / "audio.m4a"
    await _run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "color=c=black:s=320x240:r=10", "-t", str(visual_seconds),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(visual),
    ])
    await _run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000", "-t", str(audio_seconds),
        "-c:a", "aac", str(audio),
    ])
    return visual, audio


@pytest.mark.parametrize(
    ("visual_seconds", "audio_seconds", "sync_mode", "expected_duration"),
    [
        (2.0, 1.0, "repeat_audio", 2.0),
        (1.0, 2.0, "repeat_visual", 2.0),
    ],
)
def test_ffmpeg_renders_both_video_repeat_policies(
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
        await run_ffmpeg(
            build_render_command(settings), duration_ms=round(expected_duration * 1000),
            stderr_path=tmp_path / "ffmpeg.log",
        )
        result = await probe_media(output)
        assert result.has_video is True
        assert result.has_audio is True
        assert abs(result.duration_ms - round(expected_duration * 1000)) <= 250

    asyncio.run(scenario())


def test_ffmpeg_converts_gif_and_repeats_visual_until_music_ends(tmp_path):
    async def scenario():
        gif = tmp_path / "loop.gif"
        audio = tmp_path / "music.m4a"
        await _run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
            "testsrc=size=320x240:rate=10", "-t", "0.5", "-loop", "0", str(gif),
        ])
        await _run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
            "sine=frequency=600:sample_rate=48000", "-t", "1.5", "-c:a", "aac", str(audio),
        ])
        visual_info = await probe_media(gif)
        audio_info = await probe_media(audio)
        output = tmp_path / "gif-result.mp4"
        settings = RenderSettings(
            visual=gif, audio=audio, output=output, mode="replace",
            visual_is_gif=True, visual_duration_ms=visual_info.duration_ms,
            audio_duration_ms=audio_info.duration_ms, trim_start_ms=0,
            trim_end_ms=audio_info.duration_ms, sync_mode="repeat_visual",
        )
        await run_ffmpeg(
            build_render_command(settings), duration_ms=audio_info.duration_ms,
            stderr_path=tmp_path / "gif-ffmpeg.log",
        )
        result = await probe_media(output)
        assert result.has_video is True
        assert result.has_audio is True
        assert abs(result.duration_ms - audio_info.duration_ms) <= 300

    asyncio.run(scenario())


def test_extracts_audio_from_second_video(tmp_path):
    async def scenario():
        source = tmp_path / "source-video.mp4"
        extracted = tmp_path / "extracted.m4a"
        await _run([
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:r=10",
            "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000",
            "-t", "1.2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(source),
        ])
        await _extract_audio(source, extracted)
        info = await probe_media(extracted)
        assert info.has_audio is True
        assert info.has_video is False
        assert info.audio_duration_ms > 1000

    asyncio.run(scenario())
