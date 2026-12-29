import pytest

from app.media.timing import parse_timestamp, validate_trim, resolve_timeline


@pytest.mark.parametrize(("value", "expected"), [
    ("00:12.35", 12350),
    ("01:02:03.45", 3723450),
    ("2:03.4", 123400),
    ("75.25", 75250),
])
def test_parse_timestamp_accepts_centisecond_formats(value, expected):
    assert parse_timestamp(value) == expected


@pytest.mark.parametrize("value", ["", "-1", "1:60", "1:2:3:4", "abc", "00:01.999"])
def test_parse_timestamp_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        parse_timestamp(value)


def test_validate_trim_requires_nonempty_interval_inside_audio():
    assert validate_trim(1000, 5000, 6000) == (1000, 5000)
    for interval in [(0, 0), (-1, 200), (200, 100), (0, 7000)]:
        with pytest.raises(ValueError):
            validate_trim(*interval, 6000)


def test_resolve_timeline_repeats_audio_only_when_explicit():
    assert resolve_timeline(10000, 4000, "once") == ("visual", 10000)
    assert resolve_timeline(10000, 4000, "repeat_audio") == ("visual", 10000)
    with pytest.raises(ValueError):
        resolve_timeline(10000, 4000, "repeat_visual")


def test_resolve_timeline_repeats_visual_only_when_explicit():
    assert resolve_timeline(4000, 10000, "once") == ("visual", 4000)
    assert resolve_timeline(4000, 10000, "repeat_visual") == ("audio", 10000)
    with pytest.raises(ValueError):
        resolve_timeline(4000, 10000, "repeat_audio")
