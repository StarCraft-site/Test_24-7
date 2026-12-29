import re


_TIME = re.compile(r"^(?:(\d{1,3}):)?(?:(\d{1,2}):)?(\d{1,2})(?:\.(\d{1,2}))?$")


def parse_timestamp(value: str) -> int:
    """Parse seconds, MM:SS.xx, or HH:MM:SS.xx into integer milliseconds."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("زمان خالی است.")
    value = value.strip()
    parts = value.split(":")
    if len(parts) > 3 or any(not p for p in parts):
        raise ValueError("فرمت زمان معتبر نیست.")
    try:
        if len(parts) == 1:
            seconds = float(parts[0])
            if seconds < 0:
                raise ValueError
            # Keep the accepted precision explicit: at most hundredths.
            if "." in parts[0] and len(parts[0].split(".", 1)[1]) > 2:
                raise ValueError
            return round(seconds * 1000)
        if len(parts) == 2:
            minutes = int(parts[0])
            sec_part = parts[1]
            seconds = float(sec_part)
            if minutes < 0 or not 0 <= seconds < 60:
                raise ValueError
            if "." in sec_part and len(sec_part.split(".", 1)[1]) > 2:
                raise ValueError
            return (minutes * 60 * 1000) + round(seconds * 1000)
        hours, minutes = int(parts[0]), int(parts[1])
        sec_part = parts[2]
        seconds = float(sec_part)
        if hours < 0 or not 0 <= minutes < 60 or not 0 <= seconds < 60:
            raise ValueError
        if "." in sec_part and len(sec_part.split(".", 1)[1]) > 2:
            raise ValueError
        return ((hours * 3600 + minutes * 60) * 1000) + round(seconds * 1000)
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
