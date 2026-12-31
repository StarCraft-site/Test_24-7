from .models import RenderSettings
from .timing import resolve_timeline, validate_trim


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.3f}"


def build_render_command(settings: RenderSettings) -> list[str]:
    trim_start_ms, trim_end_ms = validate_trim(
        settings.trim_start_ms, settings.trim_end_ms, settings.audio_duration_ms
    )
    clip_ms = trim_end_ms - trim_start_ms
    timeline, duration_ms = resolve_timeline(
        settings.visual_duration_ms, clip_ms, settings.sync_mode
    )
    if settings.mode not in {"replace", "mix", "keep", "mute"}:
        raise ValueError("حالت ترکیب صدا معتبر نیست.")
    if settings.visual_is_gif and settings.mode in {"keep", "mix"}:
        raise ValueError("برای GIF حالت حفظ صدا یا میکس در دسترس نیست.")
    if settings.mode == "mix" and not settings.original_has_audio:
        raise ValueError("ویدئوی اصلی صدایی برای میکس ندارد؛ حالت جایگزینی را انتخاب کن.")
    if not 0 <= settings.music_volume <= 2:
        raise ValueError("بلندی موسیقی باید بین صفر تا ۲۰۰ درصد باشد.")

    args = ["-y", "-hide_banner", "-nostdin"]
    repeat_visual = timeline == "audio" and settings.sync_mode == "repeat_visual"
    if settings.visual_is_still:
        args += ["-loop", "1", "-framerate", "30"]
    elif repeat_visual or settings.visual_is_gif:
        args += ["-stream_loop", "-1"]
    args += ["-i", str(settings.visual)]
    if settings.mode in {"replace", "mix"}:
        args += ["-i", str(settings.audio)]

    graph = []
    audio_map = None
    if settings.mode in {"replace", "mix"}:
        music = (
            f"[1:a]atrim=start={_seconds(trim_start_ms)}:end={_seconds(trim_end_ms)},"
            f"asetpts=PTS-STARTPTS,volume={settings.music_volume:g},"
            "alimiter=limit=0.95"
        )
        if settings.sync_mode == "repeat_audio" and clip_ms < settings.visual_duration_ms:
            music += f",aresample=48000,aloop=loop=-1:size={round(clip_ms * 48)}"
        graph.append(music + "[music]")
        if settings.mode == "mix":
            graph.append("[0:a]anull[original]")
            graph.append("[original][music]amix=inputs=2:duration=longest:dropout_transition=2:normalize=0,alimiter=limit=0.95[aout]")
            audio_map = "[aout]"
        else:
            audio_map = "[music]"
    elif settings.mode == "keep":
        audio_map = "0:a:0?"

    if graph:
        args += ["-filter_complex", ";".join(graph)]
    args += ["-map", "0:v:0"]
    if audio_map:
        args += ["-map", audio_map]
    else:
        args += ["-an"]

    video_filter = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    if settings.subtitle_path:
        escaped = str(settings.subtitle_path).replace(":", "\\:").replace("'", "\\'")
        video_filter += f",subtitles='{escaped}'"
    args += [
        "-vf", video_filter,
        "-t", _seconds(duration_ms),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p",
    ]
    if audio_map:
        args += ["-c:a", "aac", "-b:a", "160k"]
    args += ["-movflags", "+faststart", str(settings.output)]
    return args
