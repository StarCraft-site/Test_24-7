import asyncio
import json
from pathlib import Path

from .models import MediaInfo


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
    durations = []
    for stream in streams:
        try:
            if stream.get("duration") not in (None, "N/A"):
                durations.append(float(stream["duration"]))
        except (TypeError, ValueError):
            pass
    fmt = payload.get("format", {})
    try:
        format_duration = float(fmt.get("duration", 0) or 0)
    except (TypeError, ValueError):
        format_duration = 0
    duration = max([format_duration, *durations], default=0)
    if duration <= 0:
        raise ValueError("مدت فایل قابل تشخیص نیست یا فایل خالی است.")
    return MediaInfo(
        path=path,
        duration_ms=round(duration * 1000),
        has_video=any(s.get("codec_type") == "video" for s in streams),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        format_name=fmt.get("format_name", ""),
    )
