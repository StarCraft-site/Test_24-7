from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    duration_ms: int
    video_duration_ms: int
    audio_duration_ms: int
    has_video: bool
    has_audio: bool
    format_name: str


@dataclass(frozen=True)
class RenderSettings:
    visual: Path
    audio: Path
    output: Path
    mode: str
    visual_is_gif: bool
    visual_duration_ms: int
    audio_duration_ms: int
    trim_start_ms: int
    trim_end_ms: int
    sync_mode: str = "once"
    music_volume: float = 1.0
    original_volume: float = 1.0
    fade_in_ms: int = 0
    fade_out_ms: int = 0
    original_has_audio: bool = True
