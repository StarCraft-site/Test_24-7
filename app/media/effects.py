"""Shared FFmpeg visual looks used by previews and final renders."""

EFFECT_LABELS = {
    "none": "هیچ‌کدام",
    "midnight_blue": "Midnight Blue",
    "vintage_film": "Vintage Film",
    "dreamy_blur": "Dreamy Blur",
    "cinematic_teal": "Cinematic Teal & Dark",
    "slow_shutter": "Slow Shutter / Motion Blur",
    "bleach_bypass": "Bleach Bypass / Silver Screen",
}

_EFFECT_FILTERS = {
    "midnight_blue": "eq=contrast=1.12:brightness=-0.035:saturation=0.72,colorbalance=rs=-0.02:gs=-0.01:bs=0.12",
    "vintage_film": "eq=contrast=0.96:brightness=0.025:saturation=0.68,colorbalance=rs=0.07:gs=0.025:bs=-0.045,noise=alls=5:allf=t+u,vignette=PI/5",
    "dreamy_blur": "gblur=sigma=1.4:steps=2,eq=brightness=0.025:saturation=0.9",
    "cinematic_teal": "eq=contrast=1.18:saturation=0.78,colorbalance=rs=-0.04:gs=0.025:bs=0.09:rh=0.035:gh=0.015:bh=-0.025",
    "slow_shutter": "tmix=frames=3:weights='1 2 1'",
    "bleach_bypass": "eq=contrast=1.32:saturation=0.38:brightness=-0.015,colorbalance=rs=0.015:gs=0.005:bs=-0.015",
}


def visual_filter(effect: str) -> str:
    if effect not in EFFECT_LABELS:
        raise ValueError("افکت تصویری نامعتبر است.")
    return _EFFECT_FILTERS.get(effect, "")
