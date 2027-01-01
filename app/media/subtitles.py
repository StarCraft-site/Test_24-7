import asyncio
import re
from pathlib import Path


def _ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    h, r = divmod(cs, 360000)
    m, r = divmod(r, 6000)
    s, c = divmod(r, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _group_words(words, left_limit: float, right_limit: float):
    """Turn Whisper word timestamps into readable, separately timed subtitle lines."""
    groups = []
    current = []
    group_start = group_end = None
    previous_end = None

    def flush():
        nonlocal current, group_start, group_end
        if current and group_start is not None and group_end is not None and group_end > group_start:
            text = re.sub(r"\\s+", " ", "".join(current)).strip()
            if text:
                groups.append((text, (group_start - left_limit, group_end - left_limit)))
        current = []
        group_start = group_end = None

    for word in words:
        token = (getattr(word, "word", "") or "").strip()
        if not token:
            continue
        start = max(float(word.start), left_limit)
        end = min(float(word.end), right_limit)
        if end <= start:
            continue

        gap = start - previous_end if previous_end is not None else 0
        candidate = ("".join(current) + token).strip()
        duration = end - group_start if group_start is not None else end - start
        punctuation_break = bool(re.search(r"[.!?؟؛…][\"'»”’)]*$", token))
        if current and (
            gap >= 0.65
            or duration > 5.0
            or len(candidate) > 52
        ):
            flush()

        if not current:
            group_start = start
        current.append(token)
        group_end = end
        previous_end = end

        if punctuation_break:
            flush()

    flush()
    return groups


async def transcribe_farsi(audio: Path, workspace: Path, trim_start_ms: int, trim_end_ms: int):
    from faster_whisper import WhisperModel

    model_cache = Path.home() / ".cache" / "faster-whisper"
    model = await asyncio.to_thread(
        WhisperModel, "large-v3-turbo", device="cpu", compute_type="int8",
        download_root=str(model_cache),
    )
    segments, _ = await asyncio.to_thread(
        lambda: model.transcribe(
            str(audio), language="fa", task="transcribe",
            beam_size=5, best_of=3, temperature=0,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 450, "speech_pad_ms": 180},
            condition_on_previous_text=False,
            initial_prompt="متن ترانه فارسی با نگارش درست فارسی و نشانه‌گذاری طبیعی. هر عبارت را جداگانه تشخیص بده.",
            word_timestamps=True,
        )
    )
    result = await asyncio.to_thread(list, segments)
    left_limit, right_limit = trim_start_ms / 1000, trim_end_ms / 1000
    words = []
    for seg in result:
        words.extend(getattr(seg, "words", None) or [])

    grouped = _group_words(words, left_limit, right_limit)
    if grouped:
        return [item[0] for item in grouped], [item[1] for item in grouped]

    # Fallback for models/audio where word-level timestamps are unavailable.
    lines, cues = [], []
    for seg in result:
        line = re.sub(r"\\s+", " ", (seg.text or "").strip())
        left, right = max(float(seg.start), left_limit), min(float(seg.end), right_limit)
        if line and right > left:
            lines.append(line)
            cues.append((left - left_limit, right - left_limit))
    return lines, cues


def write_ass_subtitles(path: Path, lines: list[str], cues: list[tuple[float, float]], font_name="Vazirmatn", position="low"):
    placements = {
        "very_high": (8, 960, 65),
        "high": (8, 960, 190),
        "middle": (5, 960, 540),
        "low": (2, 960, 890),
        "very_low": (2, 960, 1015),
    }
    if position not in placements:
        raise ValueError("جایگاه زیرنویس معتبر نیست.")
    alignment, pos_x, pos_y = placements[position]
    if not lines or len(lines) != len(cues):
        raise ValueError("متن و زمان‌بندی زیرنویس مطابقت ندارند.")
    header = \"\"\"[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Vazirmatn,54,&H00FFFFFF,&H000000FF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,3,1,5,100,100,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
\"\"\"
    events = []
    for line, (start, end) in zip(lines, cues):
        safe = line.replace("\\\\", r"\\\\").replace("{", r"\\{").replace("}", r"\\}")
        events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{{\\\\an{alignment}\\\\pos({pos_x},{pos_y})\\\\fad(250,250)}}{safe}")
    path.write_text(header + "\\n".join(events) + "\\n", encoding="utf-8")
