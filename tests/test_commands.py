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
        music_volume=1.0, original_volume=1.0,
        original_has_audio=True,
    )
    values.update(overrides)
    return RenderSettings(**values)


def test_repeat_audio_loops_trimmed_audio_to_visual_duration():
    command = build_render_command(settings())
    assert any("atrim=start=0.000:end=4.000" in part for part in command)
    assert any("aloop=loop=-1:size=192000" in part for part in command)
    assert command[command.index("-t") + 1] == "10.000"


def test_manual_trim_changes_effective_audio_duration_and_start_offset():
    command = build_render_command(settings(
        audio_duration_ms=20000, trim_start_ms=5000, trim_end_ms=15000,
        visual_duration_ms=4000, sync_mode="repeat_visual",
    ))
    graph = command[command.index("-filter_complex") + 1]
    assert "atrim=start=5.000:end=15.000" in graph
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



def test_visual_rain_adds_overlay_filter_without_changing_input_video():
    command = build_render_command(settings(rain_visual="heavy", rain_visual_intensity=4))
    vf = command[command.index("-vf") + 1]
    assert "geq=" in vf
    assert "T*" in vf


def test_rain_audio_is_mixed_as_independent_third_layer():
    command = build_render_command(settings(rain_audio="roof", rain_audio_intensity=2))
    graph = command[command.index("-filter_complex") + 1]
    assert any("anoisesrc" in part for part in command)
    assert "[2:a]" in graph
    assert "amix=inputs=2" in graph


def test_cinematic_rain_is_independent_from_audio_rain():
    command = build_render_command(settings(
        rain_visual="cinematic", rain_visual_intensity=5,
        rain_audio="soft", rain_audio_intensity=1,
    ))
    vf = command[command.index("-vf") + 1]
    graph = command[command.index("-filter_complex") + 1]
    assert "vignette" in vf
    assert "volume=0.0333" in graph
