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
    """Group aligned Whisper words into readable phrases without losing timestamps."""
    groups = []
    current = []
    group_start = group_end = previous_end = None

    def flush():
        nonlocal current, group_start, group_end
        if current and group_start is not None and group_end is not None:
            start = max(left_limit, group_start)
            end = min(right_limit, group_end)
            text = re.sub(r"\\s+", " ", "".join(current)).strip()
            if text and end - start >= 0.08:
                groups.append((text, (start - left_limit, end - left_limit)))
        current = []
        group_start = group_end = None

    for word in words:
        token = getattr(word, "word", "") or ""
        if not token.strip():
            continue
        try:
            start = max(float(word.start), left_limit)
            end = min(float(word.end), right_limit)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue

        gap = start - previous_end if previous_end is not None else 0.0
        candidate = "".join(current) + token
        duration = end - group_start if group_start is not None else end - start
        sentence_end = bool(re.search(r"[.!?؟…][\"'»”’)]*$", token))
        phrase_too_long = len(candidate.strip()) > 72 or duration > 7.5

        # Break on a real pause or a natural sentence boundary. The generous
        # limits prevent the old behaviour of producing many tiny subtitle lines.
        if current and (gap >= 0.85 or phrase_too_long):
            flush()

        if not current:
            group_start = start
        current.append(token)
        group_end = end
        previous_end = end

        if sentence_end:
            flush()

    flush()
    return groups


async def transcribe_farsi(audio: Path, workspace: Path, trim_start_ms: int, trim_end_ms: int):
    from faster_whisper import WhisperModel

    # large-v3 is the highest-accuracy general Whisper checkpoint. The CPU int8
    # backend keeps it usable on Actions runners without requiring a GPU.
    model_cache = Path.home() / ".cache" / "faster-whisper"
    model = await asyncio.to_thread(
        WhisperModel, "large-v3", device="cpu", compute_type="int8",
        download_root=str(model_cache),
    )
    segments, _ = await asyncio.to_thread(
        lambda: model.transcribe(
            str(audio),
            language="fa",
            task="transcribe",
            beam_size=5,
            best_of=5,
            patience=1.2,
            temperature=0,
            # VAD can incorrectly remove quiet/sustained syllables in music.
            vad_filter=False,
            condition_on_previous_text=False,
            initial_prompt="گفتار و آواز فارسی. واژه‌ها را دقیق و با املای معیار فارسی بنویس؛ نشانه‌گذاری را فقط در صورت شنیده‌شدن مکث یا پایان جمله اضافه کن.",
            word_timestamps=True,
        )
    )
    result = await asyncio.to_thread(list, segments)
    left_limit = max(0.0, trim_start_ms / 1000)
    right_limit = max(left_limit, trim_end_ms / 1000)

    words = []
    for segment in result:
        words.extend(getattr(segment, "words", None) or [])

    grouped = _group_words(words, left_limit, right_limit)
    if grouped:
        return [item[0] for item in grouped], [item[1] for item in grouped]

    # Fallback: preserve Whisper's segment-level timestamps when word alignment
    # is unavailable instead of fabricating timings.
    lines, cues = [], []
    for segment in result:
        line = re.sub(r"\\s+", " ", (segment.text or "").strip())
        start = max(float(segment.start), left_limit)
        end = min(float(segment.end), right_limit)
        if line and end - start >= 0.08:
            lines.append(line)
            cues.append((start - left_limit, end - left_limit))
    return lines, cues


def write_ass_subtitles(
    path: Path,
    lines: list[str],
    cues: list[tuple[float, float]],
    font_name="Vazirmatn",
    position="low",
):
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

    safe_font = re.sub(r"[,\\r\\n]", "", str(font_name)) or "Vazirmatn"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{safe_font},54,&H00FFFFFF,&H000000FF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,3,1,{alignment},100,100,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for line, cue in zip(lines, cues):
        start, end = map(float, cue)
        if start < 0 or end <= start:
            raise ValueError("زمان‌بندی یکی از جمله‌های زیرنویس نامعتبر است.")
        safe = str(line).replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
        # ASS override tags require a single backslash in the generated file.
        tags = f"{{\\an{alignment}\\pos({pos_x},{pos_y})\\fad(100,120)}}"
        events.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{tags}{safe}"
        )
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
