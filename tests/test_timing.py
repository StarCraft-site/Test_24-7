import pytest

from app.media.timing import parse_timestamp, parse_trim_range, validate_trim, resolve_timeline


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


def test_parse_trim_range_zero_selects_the_entire_audio():
    assert parse_trim_range("0", 125000) == (0, 125000)


def test_parse_trim_range_accepts_two_newline_separated_timestamps():
    assert parse_trim_range("1:00.00\n2:00.00", 180000) == (60000, 120000)


@pytest.mark.parametrize("value", ["", "1:00.00", "2:00.00\n1:00.00", "0\n0"])
def test_parse_trim_range_rejects_invalid_input(value):
    with pytest.raises(ValueError):
        parse_trim_range(value, 180000)


def test_parse_trim_range_can_start_at_zero_when_an_end_is_explicit():
    assert parse_trim_range("0\n2:00.00", 180000) == (0, 120000)
