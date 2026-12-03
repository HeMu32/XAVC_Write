"""Canonical selections shared by the encoder and independent readers."""
import re


CUSTOM_RESOLUTIONS = (1080, 2160)
CUSTOM_FRAME_RATES = (30000, 60000)
CUSTOM_BITRATES = (16, 25, 35, 50, 60)
X264_PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium",
                "slow", "slower", "veryslow", "placebo")
_BUILTIN = {
    (1080, 30000, 16): "hd16_2997",
    (1080, 30000, 50): "hd50_2997",
    (1080, 60000, 25): "hd25_5994",
    (1080, 60000, 50): "hd50_5994",
    (2160, 30000, 60): "uhd60_2997",
}


def custom_preset_id(height, fps_num, mbps):
    if (any(type(value) is not int for value in (height, fps_num, mbps))
            or height not in CUSTOM_RESOLUTIONS or fps_num not in CUSTOM_FRAME_RATES
            or mbps not in CUSTOM_BITRATES or (height, fps_num) == (2160, 60000)
            or (height, fps_num, mbps) == (1080, 30000, 60)):
        raise ValueError("Unsupported XAVC-S resolution, frame rate or bitrate combination")
    return _BUILTIN.get((height, fps_num, mbps), f"custom-{height}-{fps_num}-{mbps}")


def custom_fields(key):
    match = re.fullmatch(r"custom-(1080|2160)-(30000|60000)-(16|25|35|50|60)", key)
    if not match:
        raise ValueError(f"Unknown encoding profile: {key}")
    height, fps_num, mbps = map(int, match.groups())
    if custom_preset_id(height, fps_num, mbps) != key:
        raise ValueError("Noncanonical encoding profile")
    if height == 2160:
        return 3840, height, fps_num, mbps, 51, 15
    level = 42 if fps_num == 60000 else (40 if mbps <= 25 else 41)
    return 1920, height, fps_num, mbps, level, 30 if level != 41 else 15


def codec_name(width, height, level):
    level_name = {40: "L4", 41: "L41", 42: "L42", 51: "L51"}[level]
    return f"AVC_{width}_{height}_HP@{level_name}"
