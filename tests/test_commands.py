from pathlib import Path

import pytest

from app.media.commands import build_render_command
from app.media.models import RenderSettings


def settings(**overrides):
    values = dict(
        visual=Path("/tmp/visual.mp4"), audio=Path("/tmp/audio.mp3"),
        output=Path("/tmp/out.mp4"), mode="replace", visual_is_gif=False,
        visual_duration_ms=10000, audio_duration_ms=4000,
        trim_start_ms=0, trim_end_ms=4000, sync_mode="repeat_audio",
        music_volume=1.0, original_volume=1.0, fade_in_ms=0, fade_out_ms=0,
        original_has_audio=True,
    )
    values.update(overrides)
    return RenderSettings(**values)


def test_repeat_audio_loops_trimmed_audio_to_visual_duration():
    command = build_render_command(settings())
    assert any("aloop=loop=-1:size=192000" in part for part in command)
    assert command[command.index("-t") + 1] == "10.000"


def test_repeat_visual_loops_visual_until_trimmed_audio_ends():
    command = build_render_command(settings(
        visual_duration_ms=4000, audio_duration_ms=10000,
        trim_end_ms=10000, sync_mode="repeat_visual",
    ))
    assert command[:command.index("-i")].count("-stream_loop") == 1
    assert command[command.index("-t") + 1] == "10.000"


def test_mix_rejects_video_without_original_audio():
    with pytest.raises(ValueError, match="صدایی برای میکس"):
        build_render_command(settings(mode="mix", original_has_audio=False))


def test_keep_mode_does_not_add_unused_music_filter_graph():
    command = build_render_command(settings(mode="keep"))
    assert "-filter_complex" not in command
    assert "-map" in command


def test_fade_out_uses_music_end_when_audio_is_not_repeated():
    command = build_render_command(settings(
        sync_mode="once", fade_out_ms=1000,
    ))
    graph = command[command.index("-filter_complex") + 1]
    assert "afade=t=out:st=3.000:d=1.000" in graph


def test_fade_out_uses_visual_end_when_audio_is_repeated():
    command = build_render_command(settings(
        sync_mode="repeat_audio", fade_out_ms=1000,
    ))
    graph = command[command.index("-filter_complex") + 1]
    assert "afade=t=out:st=9.000:d=1.000" in graph
