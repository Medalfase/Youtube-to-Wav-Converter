"""Output formats, presets and the validity rules that tie them together.

Every value the user can choose is checked against a fixed table here, so no
user-provided string ever reaches an FFmpeg command line.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Optional

FORMATS = ("wav", "aiff", "flac", "mp3", "m4a", "original")
SAMPLE_RATES = (44100, 48000, 96000)          # None means "keep source rate"
BIT_DEPTHS = ("16", "24", "32f")               # None means "best match for source"
CHANNEL_MODES = ("original", "mono", "stereo")
MP3_BITRATES = (128, 192, 256, 320)
AAC_BITRATES = (128, 192, 256, 320)

# Which bit depths each lossless format can store.
LOSSLESS_DEPTHS = {
    "wav": ("16", "24", "32f"),
    "aiff": ("16", "24", "32f"),
    "flac": ("16", "24"),
}
# Sample rates each lossy codec can actually encode.
LOSSY_MAX_RATE = {"mp3": 48000, "m4a": 96000}

EXTENSIONS = {"wav": "wav", "aiff": "aiff", "flac": "flac", "mp3": "mp3", "m4a": "m4a"}


class OptionsError(ValueError):
    """Raised when a combination of options cannot be produced."""


@dataclass(frozen=True)
class ConvertOptions:
    format: str = "wav"
    sample_rate: Optional[int] = None   # None = keep the source rate
    bit_depth: Optional[str] = None     # None = best match for the source
    channels: str = "original"
    bitrate_kbps: Optional[int] = None  # MP3 / M4A only

    def to_dict(self) -> dict:
        return asdict(self)


PRESETS: dict[str, dict] = {
    "qlab": {
        "label": "QLab",
        "description": "WAV · 48 kHz · 24-bit · stereo",
        "options": ConvertOptions("wav", 48000, "24", "stereo"),
    },
    "protools": {
        "label": "Pro Tools",
        "description": "WAV · 48 kHz · 24-bit · keeps source channels",
        "options": ConvertOptions("wav", 48000, "24", "original"),
    },
    "standard_wav": {
        "label": "Standard WAV",
        "description": "WAV · 44.1 kHz · 16-bit (dithered)",
        "options": ConvertOptions("wav", 44100, "16", "original"),
    },
    "mp3_320": {
        "label": "MP3 320",
        "description": "MP3 · 320 kbps",
        "options": ConvertOptions("mp3", None, None, "original", 320),
    },
    "original": {
        "label": "Original",
        "description": "Keeps the source codec and quality (no re-encode)",
        "options": ConvertOptions("original", None, None, "original"),
    },
}

DEFAULT_PRESET = "qlab"


def validate(raw: dict | None) -> ConvertOptions:
    """Turn untrusted request data into a valid ConvertOptions or raise."""
    raw = dict(raw or {})
    preset = raw.pop("preset", None)
    if preset is not None:
        if preset not in PRESETS:
            raise OptionsError(f"Unknown preset: {preset!r}")
        base = PRESETS[preset]["options"]
        # Fields sent explicitly alongside a preset override it.
        overrides = {k: v for k, v in raw.items() if v is not None and k in ConvertOptions.__dataclass_fields__}
        opts = replace(base, **_coerce(overrides)) if overrides else base
    else:
        opts = ConvertOptions(**_coerce({k: v for k, v in raw.items() if k in ConvertOptions.__dataclass_fields__}))
    _check(opts)
    return opts


def _coerce(d: dict) -> dict:
    out = dict(d)
    if out.get("sample_rate") in ("", "original"):
        out["sample_rate"] = None
    if out.get("sample_rate") is not None:
        try:
            out["sample_rate"] = int(out["sample_rate"])
        except (TypeError, ValueError):
            raise OptionsError("sample_rate must be a number") from None
    if out.get("bit_depth") in ("", "auto"):
        out["bit_depth"] = None
    if out.get("bit_depth") is not None:
        out["bit_depth"] = str(out["bit_depth"])
    if out.get("bitrate_kbps") in ("",):
        out["bitrate_kbps"] = None
    if out.get("bitrate_kbps") is not None:
        try:
            out["bitrate_kbps"] = int(out["bitrate_kbps"])
        except (TypeError, ValueError):
            raise OptionsError("bitrate_kbps must be a number") from None
    return out


def _check(o: ConvertOptions) -> None:
    if o.format not in FORMATS:
        raise OptionsError(f"Unsupported format: {o.format!r}")
    if o.channels not in CHANNEL_MODES:
        raise OptionsError(f"Unsupported channel mode: {o.channels!r}")
    if o.sample_rate is not None and o.sample_rate not in SAMPLE_RATES:
        raise OptionsError(f"Unsupported sample rate: {o.sample_rate}")
    if o.bit_depth is not None and o.bit_depth not in BIT_DEPTHS:
        raise OptionsError(f"Unsupported bit depth: {o.bit_depth!r}")

    if o.format == "original":
        if o.sample_rate or o.bit_depth or o.channels != "original" or o.bitrate_kbps:
            raise OptionsError("'Original' keeps the source stream untouched; it takes no other settings")
        return

    if o.format in LOSSLESS_DEPTHS:
        if o.bitrate_kbps:
            raise OptionsError(f"{o.format.upper()} is lossless; it has no bitrate setting")
        if o.bit_depth and o.bit_depth not in LOSSLESS_DEPTHS[o.format]:
            raise OptionsError(f"{o.format.upper()} cannot store {o.bit_depth}-bit audio")
    else:
        if o.bit_depth:
            raise OptionsError(f"{o.format.upper()} is a lossy format; bit depth does not apply")
        if o.sample_rate and o.sample_rate > LOSSY_MAX_RATE[o.format]:
            raise OptionsError(f"{o.format.upper()} supports at most {LOSSY_MAX_RATE[o.format] // 1000} kHz")
        allowed = MP3_BITRATES if o.format == "mp3" else AAC_BITRATES
        if o.bitrate_kbps is not None and o.bitrate_kbps not in allowed:
            raise OptionsError(f"Unsupported bitrate for {o.format.upper()}: {o.bitrate_kbps}")


def public_catalog() -> dict:
    """Everything the UI needs to render selectors and presets."""
    return {
        "formats": list(FORMATS),
        "sample_rates": list(SAMPLE_RATES),
        "bit_depths": list(BIT_DEPTHS),
        "channels": list(CHANNEL_MODES),
        "mp3_bitrates": list(MP3_BITRATES),
        "aac_bitrates": list(AAC_BITRATES),
        "lossless_depths": {k: list(v) for k, v in LOSSLESS_DEPTHS.items()},
        "lossy_max_rate": LOSSY_MAX_RATE,
        "default_preset": DEFAULT_PRESET,
        "presets": {
            key: {"label": p["label"], "description": p["description"], "options": p["options"].to_dict()}
            for key, p in PRESETS.items()
        },
    }
