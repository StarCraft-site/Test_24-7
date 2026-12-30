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
        music_volume=1.0,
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




def test_music_volume_is_applied_and_limited():
    command = build_render_command(settings(music_volume=1.5))
    graph = command[command.index("-filter_complex") + 1]
    assert "volume=1.5" in graph
    assert "alimiter=limit=0.95" in graph


def test_mix_keeps_original_audio_at_native_level_and_music_gain_independent():
    command = build_render_command(settings(mode="mix", music_volume=0.5))
    graph = command[command.index("-filter_complex") + 1]
    assert "[0:a]anull[original]" in graph
    assert "volume=0.5" in graph
    assert "normalize=0" in graph


def test_music_can_be_muted_without_removing_video():
    command = build_render_command(settings(music_volume=0))
    graph = command[command.index("-filter_complex") + 1]
    assert "volume=0" in graph


def test_static_sticker_is_held_as_a_video_for_the_selected_audio_duration():
    command = build_render_command(settings(
        visual=Path("/tmp/sticker.png"), visual_is_still=True,
        visual_is_gif=False, visual_duration_ms=6000,
        audio_duration_ms=6000, trim_start_ms=0, trim_end_ms=6000,
        sync_mode="once",
    ))
    assert command[command.index("-loop") + 1] == "1"
    assert command[command.index("-framerate") + 1] == "30"
    assert command[command.index("-t") + 1] == "6.000"



@pytest.mark.parametrize("effect, expected", [
    ("midnight_blue", "colorbalance"),
    ("vintage_film", "noise"),
    ("dreamy_blur", "gblur"),
    ("cinematic_teal", "colorbalance"),
    ("slow_shutter", "tmix"),
    ("bleach_bypass", "saturation=0.38"),
])
def test_selected_visual_effect_is_added_to_video_filter(effect, expected):
    command = build_render_command(settings(visual_effect=effect))
    video_filter = command[command.index("-vf") + 1]
    assert expected in video_filter


def test_no_effect_keeps_video_filter_to_even_dimensions_only():
    command = build_render_command(settings(visual_effect="none"))
    assert command[command.index("-vf") + 1] == "scale=trunc(iw/2)*2:trunc(ih/2)*2"


def test_unknown_visual_effect_is_rejected():
    with pytest.raises(ValueError, match="افکت تصویری نامعتبر"):
        build_render_command(settings(visual_effect="not-real"))
