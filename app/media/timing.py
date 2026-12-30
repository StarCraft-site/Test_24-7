import re


_SECONDS = re.compile(r"^\d+(?:\.\d{1,2})?$")


def _parse_seconds(value: str) -> int:
    if not _SECONDS.fullmatch(value):
        raise ValueError("بخش ثانیه باید عددی با حداکثر دو رقم اعشار باشد.")
    whole, dot, fraction = value.partition(".")
    return int(whole) * 1000 + int((fraction + "00")[:2]) * 10


def parse_timestamp(value: str) -> int:
    """Parse seconds, MM:SS.xx, or HH:MM:SS.xx into integer milliseconds."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("زمان خالی است.")
    parts = value.strip().split(":")
    if len(parts) > 3 or any(not part for part in parts):
        raise ValueError("فرمت زمان معتبر نیست.")
    try:
        if len(parts) == 1:
            return _parse_seconds(parts[0])
        if len(parts) == 2:
            if not parts[0].isdigit():
                raise ValueError
            seconds_ms = _parse_seconds(parts[1])
            if seconds_ms >= 60_000:
                raise ValueError
            return int(parts[0]) * 60_000 + seconds_ms
        if not parts[0].isdigit() or not parts[1].isdigit():
            raise ValueError
        seconds_ms = _parse_seconds(parts[2])
        minutes = int(parts[1])
        if minutes >= 60 or seconds_ms >= 60_000:
            raise ValueError
        return (int(parts[0]) * 3600 + minutes * 60) * 1000 + seconds_ms
    except (ValueError, OverflowError):
        raise ValueError("زمان نامعتبر است؛ نمونه: 00:12.35 یا 01:02:03.45")


def validate_trim(start_ms: int, end_ms: int, duration_ms: int) -> tuple[int, int]:
    if start_ms < 0 or end_ms <= start_ms or end_ms > duration_ms:
        raise ValueError("بازه برش باید مثبت، غیرخالی و داخل مدت فایل صوتی باشد.")
    return start_ms, end_ms


def resolve_timeline(visual_ms: int, audio_ms: int, sync_mode: str) -> tuple[str, int]:
    if visual_ms <= 0 or audio_ms <= 0:
        raise ValueError("مدت فایل‌ها قابل تشخیص نیست.")
    if visual_ms == audio_ms:
        if sync_mode not in ("once", None):
            raise ValueError("برای فایل‌های هم‌مدت نیازی به تکرار نیست.")
        return "visual", visual_ms
    if audio_ms < visual_ms:
        if sync_mode not in ("once", "repeat_audio"):
            raise ValueError("در این حالت فقط تکرار موسیقی امکان‌پذیر است.")
        return "visual", visual_ms
    if sync_mode not in ("once", "repeat_visual"):
        raise ValueError("در این حالت فقط تکرار تصویر امکان‌پذیر است.")
    return ("audio", audio_ms) if sync_mode == "repeat_visual" else ("visual", visual_ms)


def parse_trim_range(value: str, duration_ms: int) -> tuple[int, int]:
    """Parse either '0' for the full audio or two newline-separated timestamps."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("زمان‌بندی خالی است.")
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if len(lines) == 1 and lines[0] == "0":
        return 0, duration_ms
    if len(lines) != 2:
        raise ValueError("برای انتخاب بازه باید دقیقاً دو زمان، هرکدام در یک خط، وارد شود.")
    start_ms = parse_timestamp(lines[0])
    end_ms = parse_timestamp(lines[1])
    return validate_trim(start_ms, end_ms, duration_ms)
