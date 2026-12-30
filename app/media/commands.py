from .models import RenderSettings
from .timing import resolve_timeline, validate_trim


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
    profiles = {
        "soft": (5, 58, 1.0, 0.9),
        "normal": (9, 48, 1.5, 1.2),
        "heavy": (14, 37, 2.0, 1.6),
        "torrential": (20, 29, 2.8, 2.0),
        "cinematic": (12, 39, 2.1, 1.5),
    }
    drops, spacing, width, speed = profiles[kind]
    drops = max(3, round(drops * intensity / 3))
    brightness = 18 + intensity * 7
    layers = []
    for i in range(drops):
        seed = i + 1
        stride = spacing + (seed * 11) % 17
        thickness = width + (seed % 3) * 0.35
        length = 7 + (seed * 13) % (9 + intensity * 5)
        drift = speed + (seed % 5) * 0.23
        layers.append(
            f"if(lt(mod(X+Y*0.36+T*{drift:.3f}+{seed * 19}\\,{stride})\\,{thickness:.2f})"
            f"*lt(mod(Y+T*{drift * 1.7:.3f}+{seed * 31}\\,{stride * 1.9:.2f})\\,{length})"
            f"\\,{brightness}\\,0)"
        )
    rain = "+".join(layers)
    red = f"r(X\\,Y)+({rain})"
    green = f"g(X\\,Y)+({rain})"
    blue = f"b(X\\,Y)+({rain})"
    result = f"format=gbrp,geq=r='{red}':g='{green}':b='{blue}',format=yuv420p"
    if kind == "cinematic":
        result += ",eq=contrast=1.04:saturation=0.94,vignette=PI/5"
    return result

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
        music = (f"[1:a]atrim=start={_seconds(trim_start_ms)}:end={_seconds(trim_end_ms)},"
                 f"asetpts=PTS-STARTPTS,volume={settings.music_volume:g}")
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
