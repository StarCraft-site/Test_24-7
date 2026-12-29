from .models import RenderSettings
from .timing import resolve_timeline


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.3f}"


def build_render_command(settings: RenderSettings) -> list[str]:
    timeline, duration_ms = resolve_timeline(
        settings.visual_duration_ms,
        settings.trim_end_ms - settings.trim_start_ms,
        settings.sync_mode,
    )
    if settings.mode not in {"replace", "mix", "keep", "mute"}:
        raise ValueError("حالت ترکیب صدا معتبر نیست.")
    if settings.visual_is_gif and settings.mode in {"keep", "mix"}:
        raise ValueError("برای GIF حالت حفظ صدا یا میکس در دسترس نیست.")
    if settings.mode == "mix" and not settings.original_has_audio:
        raise ValueError("ویدئوی اصلی صدایی برای میکس ندارد؛ حالت جایگزینی را انتخاب کن.")
    if not 0 <= settings.music_volume <= 2 or not 0 <= settings.original_volume <= 2:
        raise ValueError("بلندی صدا باید بین صفر تا ۲۰۰ درصد باشد.")
    clip_ms = settings.trim_end_ms - settings.trim_start_ms
    if clip_ms <= 0:
        raise ValueError("بازه برش موسیقی معتبر نیست.")

    args = ["-y", "-hide_banner", "-nostdin"]
    repeat_visual = timeline == "audio" and settings.sync_mode == "repeat_visual"
    if repeat_visual or settings.visual_is_gif:
        args += ["-stream_loop", "-1"]
    args += ["-i", str(settings.visual), "-i", str(settings.audio)]

    if settings.mode in {"replace", "mix"}:
        music = (
            f"[1:a]atrim=start={_seconds(settings.trim_start_ms)}:"
            f"end={_seconds(settings.trim_end_ms)},asetpts=PTS-STARTPTS,"
            f"volume={settings.music_volume:g}"
        )
        if settings.sync_mode == "repeat_audio" and clip_ms < settings.visual_duration_ms:
            music += f",aresample=48000,aloop=loop=-1:size={round(clip_ms * 48)}"
        if settings.fade_in_ms > 0:
            music += f",afade=t=in:st=0:d={_seconds(settings.fade_in_ms)}"
        music_end_ms = (
            duration_ms
            if settings.sync_mode == "repeat_audio" or clip_ms >= settings.visual_duration_ms
            else clip_ms
        )
        if settings.fade_out_ms > 0 and settings.fade_out_ms < music_end_ms:
            music += (
                f",afade=t=out:st={_seconds(music_end_ms-settings.fade_out_ms)}:"
                f"d={_seconds(settings.fade_out_ms)}"
            )
        music += "[music]"
        if settings.mode == "mix":
            graph = (
                music + ";"
                f"[0:a]volume={settings.original_volume:g}[original];"
                "[original][music]amix=inputs=2:duration=longest:dropout_transition=2,"
                "alimiter=limit=0.95[aout]"
            )
            audio_map = "[aout]"
        else:
            graph = music
            audio_map = "[music]"
        args += ["-filter_complex", graph]
    else:
        audio_map = None

    args += ["-map", "0:v:0"]
    if settings.mode == "keep":
        args += ["-map", "0:a:0?"]
    elif settings.mode in {"replace", "mix"}:
        args += ["-map", audio_map]
    else:
        args += ["-an"]

    args += [
        "-t", _seconds(duration_ms),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
    ]
    if settings.mode != "mute":
        args += ["-c:a", "aac", "-b:a", "160k"]
    if settings.mode == "keep":
        args += ["-af", f"volume={settings.original_volume:g}"]
    args += ["-movflags", "+faststart", str(settings.output)]
    return args
