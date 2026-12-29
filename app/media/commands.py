from .models import RenderSettings
from .timing import resolve_timeline


RAIN_AUDIO = {
    "soft": ("white", "highpass=f=900,lowpass=f=7000", 0.10),
    "normal": ("white", "highpass=f=500,lowpass=f=8500", 0.18),
    "heavy": ("white", "highpass=f=250,lowpass=f=10000", 0.27),
    "torrential": ("white", "highpass=f=120,lowpass=f=12000", 0.38),
    "roof": ("white", "highpass=f=250,lowpass=f=3500", 0.32),
    "thunder": ("brown", "lowpass=f=500", 0.42),
}


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.3f}"


def _rain_video_filter(kind: str, intensity: int) -> str:
    levels = {"soft": 12, "normal": 26, "heavy": 48, "torrential": 78, "cinematic": 58}
    count = max(1, round(levels[kind] * intensity / 3))
    speed = 3 + intensity * 2
    filters = []
    for i in range(count):
        seed = i + 1
        width = 1 if i % 4 else 2
        height = 7 + (seed * 13) % (9 + intensity * 5)
        opacity = 0.14 + intensity * 0.035
        x = f"mod({seed * 97}+t*{0.12 + (seed % 5) * 0.025:.3f},{'iw'})"
        y = f"mod({seed * 53}+t*{speed + seed % 4},{'ih'})"
        filters.append(
            f"drawbox=x='{x}':y='{y}':w={width}:h={height}:"
            f"color=white@{opacity:.3f}:t=fill"
        )
    if kind == "cinematic":
        filters.extend(["eq=contrast=1.04:saturation=0.94", "vignette=PI/5"])
    return ",".join(filters)


def build_render_command(settings: RenderSettings) -> list[str]:
    clip_ms = settings.audio_duration_ms
    timeline, duration_ms = resolve_timeline(
        settings.visual_duration_ms, clip_ms, settings.sync_mode
    )
    if settings.mode not in {"replace", "mix", "keep", "mute"}:
        raise ValueError("حالت ترکیب صدا معتبر نیست.")
    if settings.visual_is_gif and settings.mode in {"keep", "mix"}:
        raise ValueError("برای GIF حالت حفظ صدا یا میکس در دسترس نیست.")
    if settings.mode == "mix" and not settings.original_has_audio:
        raise ValueError("ویدئوی اصلی صدایی برای میکس ندارد؛ حالت جایگزینی را انتخاب کن.")
    if not 0 <= settings.music_volume <= 2 or not 0 <= settings.original_volume <= 2:
        raise ValueError("بلندی صدا باید بین صفر تا ۲۰۰ درصد باشد.")
    if settings.rain_visual and settings.rain_visual not in {"soft", "normal", "heavy", "torrential", "cinematic"}:
        raise ValueError("نوع افکت تصویری باران معتبر نیست.")
    if settings.rain_audio and settings.rain_audio not in RAIN_AUDIO:
        raise ValueError("نوع افکت صوتی باران معتبر نیست.")
    if not 1 <= settings.rain_visual_intensity <= 5 or not 1 <= settings.rain_audio_intensity <= 5:
        raise ValueError("شدت افکت باید بین ۱ تا ۵ باشد.")

    args = ["-y", "-hide_banner", "-nostdin"]
    repeat_visual = timeline == "audio" and settings.sync_mode == "repeat_visual"
    if repeat_visual or settings.visual_is_gif:
        args += ["-stream_loop", "-1"]
    args += ["-i", str(settings.visual)]
    if settings.mode in {"replace", "mix"}:
        args += ["-i", str(settings.audio)]

    rain_index = None
    if settings.rain_audio:
        color, _, _ = RAIN_AUDIO[settings.rain_audio]
        rain_index = 2 if settings.mode in {"replace", "mix"} else 1
        args += ["-f", "lavfi", "-i",
                 f"anoisesrc=color={color}:sample_rate=48000:duration={_seconds(duration_ms)}"]

    graph = []
    audio_labels = []
    if settings.mode in {"replace", "mix"}:
        music = f"[1:a]volume={settings.music_volume:g}"
        if settings.sync_mode == "repeat_audio" and clip_ms < settings.visual_duration_ms:
            music += f",aresample=48000,aloop=loop=-1:size={round(clip_ms * 48)}"
        graph.append(music + "[music]")
        audio_labels.append("[music]")
    if settings.mode == "mix":
        graph.append(f"[0:a]volume={settings.original_volume:g}[original]")
        audio_labels.append("[original]")
    elif settings.mode == "keep" and settings.original_has_audio and settings.rain_audio:
        graph.append("[0:a]anull[original]")
        audio_labels.append("[original]")
    if settings.rain_audio:
        _, filters, base_volume = RAIN_AUDIO[settings.rain_audio]
        gain = base_volume * settings.rain_audio_intensity / 3
        graph.append(f"[{rain_index}:a]{filters},volume={gain:.4f},atrim=duration={_seconds(duration_ms)},asetpts=PTS-STARTPTS[rain]")
        audio_labels.append("[rain]")

    if len(audio_labels) > 1:
        graph.append("".join(audio_labels) +
                     f"amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=2,"
                     "alimiter=limit=0.95[aout]")
        audio_map = "[aout]"
    elif audio_labels:
        audio_map = audio_labels[0]
    else:
        audio_map = None

    if graph:
        args += ["-filter_complex", ";".join(graph)]
    args += ["-map", "0:v:0"]
    if audio_map:
        args += ["-map", audio_map]
    elif settings.mode == "keep":
        args += ["-map", "0:a:0?"]
    else:
        args += ["-an"]

    vf = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    if settings.rain_visual:
        vf += "," + _rain_video_filter(settings.rain_visual, settings.rain_visual_intensity)
    args += [
        "-vf", vf, "-t", _seconds(duration_ms),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p",
    ]
    if audio_map or settings.mode == "keep":
        args += ["-c:a", "aac", "-b:a", "160k"]
    args += ["-movflags", "+faststart", str(settings.output)]
    return args
