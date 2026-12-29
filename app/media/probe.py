import asyncio
import json
from fractions import Fraction
from pathlib import Path

from .models import MediaInfo


def _stream_duration(stream: dict) -> float:
    raw_duration = stream.get("duration")
    if raw_duration not in (None, "N/A"):
        try:
            value = float(raw_duration)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    duration_ts = stream.get("duration_ts")
    time_base = stream.get("time_base")
    if duration_ts not in (None, "N/A") and time_base:
        try:
            return int(duration_ts) * float(Fraction(time_base))
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    return 0.0


async def probe_media(path: Path) -> MediaInfo:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    if proc.returncode:
        raise ValueError(f"فایل قابل خواندن نیست: {err.decode(errors='replace')[-500:]}")
    try:
        payload = json.loads(out)
    except json.JSONDecodeError as exc:
        raise ValueError("اطلاعات فایل قابل تشخیص نیست.") from exc

    streams = payload.get("streams", [])
    fmt = payload.get("format", {})
    try:
        format_duration = float(fmt.get("duration", 0) or 0)
    except (TypeError, ValueError):
        format_duration = 0.0

    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    video_duration = max((_stream_duration(s) for s in video_streams), default=0.0)
    audio_duration = max((_stream_duration(s) for s in audio_streams), default=0.0)
    if video_streams and video_duration <= 0:
        video_duration = format_duration
    if audio_streams and audio_duration <= 0:
        audio_duration = format_duration
    duration = max(format_duration, video_duration, audio_duration)
    if duration <= 0:
        raise ValueError("مدت فایل قابل تشخیص نیست یا فایل خالی است.")

    return MediaInfo(
        path=path,
        duration_ms=round(duration * 1000),
        video_duration_ms=round(video_duration * 1000),
        audio_duration_ms=round(audio_duration * 1000),
        has_video=bool(video_streams),
        has_audio=bool(audio_streams),
        format_name=fmt.get("format_name", ""),
    )
