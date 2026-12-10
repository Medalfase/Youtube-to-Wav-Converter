"""FFmpeg / ffprobe wrapper: probing, command building, progress, quality notes.

Commands are always built as argument lists (never through a shell) and only
from validated option values, so user input cannot inject FFmpeg arguments
or filter syntax. Metadata values are passed as single argv entries.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

from .presets import EXTENSIONS, LOSSY_MAX_RATE, ConvertOptions

LOSSY_CODECS = {"aac", "mp3", "mp2", "opus", "vorbis", "ac3", "eac3", "wmav1", "wmav2", "amr_nb", "amr_wb", "dts", "atrac3"}
LOSSLESS_CODECS = {"flac", "alac", "wavpack", "ape", "tta", "mlp", "truehd"}

# Containers that can make FFmpeg open *other* files or URLs. Refused outright.
FORBIDDEN_FORMATS = {"hls", "applehttp", "concat", "ffconcat", "dash", "image2", "rtsp", "sdp", "rtp", "tee", "lavfi", "webm_dash_manifest"}

# Sample rates the lossy encoders accept (MP3 320 kbps needs an MPEG-1 rate).
MP3_RATES = (32000, 44100, 48000)
AAC_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000, 64000, 88200, 96000)

# Headroom kept below 0 dBFS when a hot source must be turned down to fit an integer format.
PEAK_CEILING_DB = -0.1

# Where an untouched ("Original") stream copy can go.
COPY_CONTAINERS = {
    "aac": "m4a", "alac": "m4a", "mp3": "mp3", "flac": "flac",
    "opus": "opus", "vorbis": "ogg",
}


class ProbeError(RuntimeError):
    pass


class ConvertError(RuntimeError):
    pass


def ffmpeg_path() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("FFmpeg is not installed. On macOS run: brew install ffmpeg")
    return path


def ffprobe_path() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise RuntimeError("ffprobe is not installed. On macOS run: brew install ffmpeg")
    return path


@lru_cache(maxsize=1)
def ffmpeg_info() -> dict:
    """Version and the features we rely on, detected once."""
    try:
        out = subprocess.run([ffmpeg_path(), "-hide_banner", "-version"], capture_output=True, text=True, timeout=10).stdout
    except Exception as exc:  # pragma: no cover - reported in /api/health
        return {"available": False, "error": str(exc)}
    first = out.splitlines()[0] if out else ""
    return {
        "available": True,
        "version": first.replace("ffmpeg version ", "").split(" Copyright")[0],
        "soxr": "--enable-libsoxr" in out,
        "lame": "--enable-libmp3lame" in out,
    }


# --------------------------------------------------------------------------- probing

@dataclass
class StreamInfo:
    codec: str
    sample_rate: int
    channels: int
    sample_fmt: str
    bits: Optional[str]          # "16", "24", "32f", ... or None for lossy
    bit_rate: Optional[int]
    duration: Optional[float]
    lossy: bool
    channel_layout: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class ProbeResult:
    format_name: str
    duration: Optional[float]
    size: Optional[int]
    audio: StreamInfo
    tags: dict = field(default_factory=dict)
    has_video: bool = False
    has_cover: bool = False

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["audio"] = self.audio.to_dict()
        return d


def _bits_of(stream: dict) -> Optional[str]:
    codec = stream.get("codec_name", "")
    fmt = stream.get("sample_fmt", "")
    if codec in LOSSY_CODECS:
        return None
    if codec.startswith("pcm_f") or fmt in ("flt", "fltp"):
        return "32f" if "64" not in codec and fmt not in ("dbl", "dblp") else "64f"
    for key in ("bits_per_raw_sample", "bits_per_sample"):
        try:
            v = int(stream.get(key) or 0)
        except ValueError:
            v = 0
        if v:
            return str(v)
    return None


def probe(path: Path) -> ProbeResult:
    cmd = [ffprobe_path(), "-v", "error", "-protocol_whitelist", "file",
           "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise ProbeError("Timed out reading the file") from None
    if proc.returncode != 0:
        raise ProbeError("This file could not be read as audio or video")
    data = json.loads(proc.stdout or "{}")
    fmt = data.get("format", {})
    format_names = set((fmt.get("format_name") or "").split(","))
    if format_names & FORBIDDEN_FORMATS:
        raise ProbeError("Playlist and reference files are not accepted; upload the media file itself")

    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not audio:
        raise ProbeError("No audio track was found in this file")
    video = [s for s in streams if s.get("codec_type") == "video"]
    cover = any(s.get("disposition", {}).get("attached_pic") for s in video)

    def _f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    def _i(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    codec = audio.get("codec_name", "unknown")
    info = StreamInfo(
        codec=codec,
        sample_rate=_i(audio.get("sample_rate")) or 0,
        channels=_i(audio.get("channels")) or 0,
        sample_fmt=audio.get("sample_fmt", ""),
        bits=_bits_of(audio),
        bit_rate=_i(audio.get("bit_rate")) or (_i(fmt.get("bit_rate")) if codec in LOSSY_CODECS else None),
        duration=_f(audio.get("duration")) or _f(fmt.get("duration")),
        lossy=codec in LOSSY_CODECS and not (codec == "dts" and "MA" in (audio.get("profile") or "")),
        channel_layout=audio.get("channel_layout", ""),
    )
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    tags.update({k.lower(): v for k, v in (audio.get("tags") or {}).items() if k.lower() not in tags})
    return ProbeResult(
        format_name=fmt.get("format_name", ""),
        duration=_f(fmt.get("duration")) or info.duration,
        size=_i(fmt.get("size")),
        audio=info,
        tags=tags,
        has_video=any(not s.get("disposition", {}).get("attached_pic") for s in video),
        has_cover=cover,
    )


# --------------------------------------------------------------------------- planning

@dataclass
class Plan:
    args: list[str]
    extension: str
    notes: list[str]
    target_rate: Optional[int]
    target_bits: Optional[str]


def _khz(rate: int) -> str:
    return f"{rate / 1000:g} kHz"


def _codec_label(info: StreamInfo) -> str:
    if info.bit_rate and info.lossy:
        return f"{info.codec.upper()} ~{round(info.bit_rate / 1000)} kbps"
    return info.codec.upper()


def needs_peak_check(info: ProbeResult, opts: ConvertOptions) -> bool:
    """Float and lossy sources can exceed 0 dBFS; integer outputs would clip them."""
    a = info.audio
    if not (a.lossy or a.bits in ("32f", "64f")):
        return False
    if opts.format == "original":
        return a.codec not in COPY_CONTAINERS and not a.codec.startswith("pcm_")
    if opts.format in ("mp3", "m4a"):
        return False
    return opts.bit_depth != "32f" and not (opts.bit_depth is None and a.bits in ("32f", "64f") and opts.format != "flac")


def measure_peak_db(src: Path, timeout: float = 1800) -> Optional[float]:
    """Sample peak of the first audio stream in dBFS, measured in floating point."""
    cmd = [ffmpeg_path(), "-hide_banner", "-nostdin", "-nostats", "-protocol_whitelist", "file", "-i", str(src),
           "-map", "0:a:0", "-af", "astats=measure_perchannel=none:measure_overall=Peak_level", "-f", "null", "-"]
    try:
        err = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stderr
    except subprocess.TimeoutExpired:
        return None
    m = re.findall(r"Peak level dB:\s*(-?[\d.]+|-?inf)", err)
    if not m or "inf" in m[-1]:
        return None
    return float(m[-1])


def _headroom(peak_db: Optional[float], depth_label: str, notes: list[str]) -> Optional[str]:
    """Return a fixed-format volume filter when the source would clip, and say so."""
    if peak_db is None or peak_db <= PEAK_CEILING_DB:
        return None
    cut = round(peak_db - PEAK_CEILING_DB, 2)
    notes.append(f"The source peaks at {peak_db:+.1f} dBFS, above full scale. To avoid clipping in {depth_label}, "
                 f"the level was lowered by {cut:.1f} dB. Choose 32-bit float WAV or AIFF to keep the original level.")
    return f"volume=-{cut:.2f}dB"


def plan_conversion(src: Path, info: ProbeResult, opts: ConvertOptions, out_base: Path,
                    metadata: dict | None = None, source_peak_db: Optional[float] = None) -> Plan:
    """Build the FFmpeg argument list (minus progress flags) and honest notes.

    source_peak_db: measured peak (see measure_peak_db) for float/lossy sources;
    used to avoid clipping when the output is fixed-point."""
    a = info.audio
    notes: list[str] = []
    meta_args: list[str] = ["-map_metadata", "-1"]
    for key in ("title", "artist", "album", "comment"):
        value = (metadata or {}).get(key)
        if value:
            meta_args += ["-metadata", f"{key}={str(value)[:300]}"]

    head = [ffmpeg_path(), "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file,pipe",
            "-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn"]

    # ---- Original: copy the stream bit-for-bit where a standard container exists.
    if opts.format == "original":
        if a.codec in COPY_CONTAINERS:
            ext = COPY_CONTAINERS[a.codec]
            notes.append(f"Source stream ({_codec_label(a)}, {_khz(a.sample_rate)}) copied without re-encoding.")
            return Plan(head + ["-c:a", "copy"] + meta_args + [str(out_base.with_suffix("." + ext))], ext, notes, None, None)
        if a.codec.startswith("pcm_"):
            ext = "aiff" if (a.codec.endswith("be") or a.codec == "pcm_s8") else "wav"
            extra = ["-rf64", "auto"] if ext == "wav" else []
            depth = _bits_label(a.bits) if a.bits else "PCM"
            notes.append(f"Source PCM audio ({depth}, {_khz(a.sample_rate)}) copied without conversion.")
            return Plan(head + ["-c:a", "copy"] + extra + meta_args + [str(out_base.with_suffix("." + ext))], ext, notes, None, None)
        # Codec has no standard standalone container (AC-3, WMA, DTS...): decode to FLAC.
        notes.append(f"{a.codec.upper()} cannot be stored on its own in a common file type, so the decoded audio "
                     "was saved as lossless FLAC.")
        target_bits = "24" if (a.lossy or (a.bits and a.bits not in ("16",))) else "16"
        gain = _headroom(source_peak_db, f"{target_bits}-bit FLAC", notes)
        args = head + (["-af", f"aformat=sample_fmts=flt,{gain}"] if gain else []) + ["-c:a", "flac"]
        args += ["-sample_fmt", "s32", "-bits_per_raw_sample", "24"] if target_bits == "24" else ["-sample_fmt", "s16"]
        return Plan(args + meta_args + [str(out_base.with_suffix(".flac"))], "flac", notes, None, target_bits)

    fmt = opts.format
    ext = EXTENSIONS[fmt]
    lossless_out = fmt in ("wav", "aiff", "flac")

    # ---- Sample rate
    target_rate = opts.sample_rate or a.sample_rate
    if not lossless_out and target_rate > LOSSY_MAX_RATE[fmt]:
        target_rate = LOSSY_MAX_RATE[fmt]
        notes.append(f"{fmt.upper()} supports at most {_khz(target_rate)}; resampled from {_khz(a.sample_rate)}.")
    elif not lossless_out and target_rate not in (MP3_RATES if fmt == "mp3" else AAC_RATES):
        candidates = (44100, 48000)
        target_rate = next((r for r in candidates if r >= target_rate), 48000)
        notes.append(f"{_khz(a.sample_rate)} can't be encoded as {fmt.upper()} at full bitrate; "
                     f"resampled to {_khz(target_rate)}.")
    resampling = target_rate != a.sample_rate
    if resampling and target_rate > a.sample_rate:
        notes.append(f"Upsampled from {_khz(a.sample_rate)} to {_khz(target_rate)} for compatibility. "
                     "This does not add any detail that was not in the source.")
    elif resampling and not notes:
        notes.append(f"Downsampled from {_khz(a.sample_rate)} to {_khz(target_rate)} with a high-quality resampler.")

    # ---- Channels
    # Mixing happens inside our filter chain (fixed strings only), so levels are
    # predictable: mono->stereo duplicates at full level (FFmpeg's default would
    # drop 3 dB) and stereo->mono averages the two sides (no clipping).
    channel_args: list[str] = []
    pre_filters: list[str] = []
    out_layout: Optional[str] = None
    channels_changed = False
    if opts.channels == "mono" and a.channels != 1:
        channel_args = ["-ac", "1"]
        channels_changed = True
        if a.channels == 2:
            pre_filters.append("pan=mono|c0=0.5*c0+0.5*c1")
        else:
            out_layout = "mono"
        notes.append(f"Mixed down from {a.channels} channels to mono.")
    elif (opts.channels == "stereo" and a.channels != 2) or (fmt == "mp3" and opts.channels == "original" and a.channels > 2):
        channel_args = ["-ac", "2"]
        channels_changed = True
        if a.channels == 1:
            pre_filters.append("pan=stereo|c0=c0|c1=c0")
            notes.append("Mono source placed on both stereo channels at full level (it is still mono content).")
        else:
            out_layout = "stereo"
            why = " (MP3 holds at most 2 channels)" if opts.channels == "original" else ""
            notes.append(f"Mixed down from {a.channels} channels to stereo{why}.")

    # ---- Bit depth / codec
    target_bits: Optional[str] = None
    codec_args: list[str]
    if lossless_out:
        if opts.bit_depth:
            target_bits = opts.bit_depth
        elif a.bits in ("16",) and not resampling and not channels_changed:
            target_bits = "16"
        elif a.bits in ("32f", "64f") and fmt != "flac":
            target_bits = "32f"
        else:
            target_bits = "24"
        if fmt == "flac" and target_bits == "32f":
            target_bits = "24"
        codec = {
            ("wav", "16"): "pcm_s16le", ("wav", "24"): "pcm_s24le", ("wav", "32f"): "pcm_f32le",
            ("aiff", "16"): "pcm_s16be", ("aiff", "24"): "pcm_s24be", ("aiff", "32f"): "pcm_f32be",
            ("flac", "16"): "flac", ("flac", "24"): "flac",
        }[(fmt, target_bits)]
        codec_args = ["-c:a", codec]
        if fmt == "flac":
            codec_args += ["-compression_level", "5"]
            if target_bits == "24":
                codec_args += ["-bits_per_raw_sample", "24"]
        if fmt == "wav":
            codec_args += ["-rf64", "auto"]
        if fmt == "aiff":
            codec_args += ["-write_id3v2", "0"]
            out_ch = 1 if opts.channels == "mono" else 2 if opts.channels == "stereo" else a.channels
            est = (info.duration or 0) * target_rate * out_ch * {"16": 2, "24": 3, "32f": 4}[target_bits]
            if est > 4_000_000_000:
                raise ConvertError("This would be larger than 4 GB, which AIFF can't hold. "
                                   "Choose WAV (it switches to RF64 automatically) or FLAC.")
        if target_bits != "32f":
            gain = _headroom(source_peak_db, f"{_bits_label(target_bits)} {fmt.upper()}", notes)
            if gain:
                pre_filters.insert(0, gain)

        if a.lossy:
            notes.append(f"Source is lossy ({_codec_label(a)}). The {fmt.upper()} holds that audio exactly, "
                         "but cannot restore detail the source had already discarded.")
        elif a.bits and target_bits and _depth_rank(target_bits) > _depth_rank(a.bits):
            notes.append(f"Stored as {_bits_label(target_bits)} for workflow compatibility; "
                         f"the resolution is still that of the {_bits_label(a.bits)} source.")
    else:
        bitrate = opts.bitrate_kbps or (320 if fmt == "mp3" else 256)
        codec_args = (["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"] if fmt == "mp3"
                      else ["-c:a", "aac", "-b:a", f"{bitrate}k", "-movflags", "+faststart"])
        if a.lossy:
            notes.append(f"Source is already lossy ({_codec_label(a)}); re-encoding to {fmt.upper()} costs a little "
                         "more quality. Choose Original to keep the source stream as-is.")

    # ---- Resampling / dither in one aresample stage (static strings only).
    if pre_filters:
        pre_filters.insert(0, "aformat=sample_fmts=flt")
    exact_16 = a.bits == "16" and not resampling and not pre_filters and not a.lossy
    dither = target_bits == "16" and not exact_16
    filters = []
    if resampling or dither or pre_filters or out_layout or target_bits in ("16", "24", "32f"):
        parts = []
        if ffmpeg_info().get("soxr"):
            parts += ["resampler=soxr", "precision=28"]
        parts.append(f"osr={target_rate}")
        if out_layout:
            parts.append(f"ochl={out_layout}")
        if target_bits:
            parts.append("osf=" + {"16": "s16", "24": "s32", "32f": "flt"}[target_bits])
        if dither:
            parts.append("dither_method=triangular")
            notes.append("Reduced to 16-bit with TPDF dither (avoids truncation distortion).")
        filters = ["-af", ",".join(pre_filters + ["aresample=" + ":".join(parts)])]

    args = head + channel_args + filters + ["-ar", str(target_rate)] + codec_args + meta_args
    args.append(str(out_base.with_suffix("." + ext)))
    return Plan(args, ext, notes, target_rate, target_bits)


def _depth_rank(bits: str) -> int:
    return {"8": 8, "16": 16, "20": 20, "24": 24, "32": 32, "32f": 33, "64f": 64}.get(bits, 0)


def _bits_label(bits: str) -> str:
    return "32-bit float" if bits == "32f" else f"{bits}-bit"


# --------------------------------------------------------------------------- running

_TIME_RE = re.compile(r"^out_time_(?:us|ms)=(\d+)$")


def run_ffmpeg(args: list[str], duration: Optional[float], on_progress: Callable[[float], None],
               register: Callable[[subprocess.Popen], None] | None = None, timeout: float = 3 * 3600) -> None:
    """Run FFmpeg, reporting progress 0..1 parsed from `-progress pipe:1`."""
    full = args[:1] + ["-progress", "pipe:1", "-nostats", "-loglevel", "error"] + args[1:]
    proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if register:
        register(proc)
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            m = _TIME_RE.match(line.strip())
            if m and duration:
                on_progress(min(int(m.group(1)) / 1_000_000 / duration, 0.999))
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise ConvertError("Conversion took too long and was stopped") from None
    err = proc.stderr.read() if proc.stderr else ""
    if proc.returncode != 0:
        if proc.returncode < 0:
            raise ConvertError("Conversion was cancelled")
        raise ConvertError("FFmpeg could not convert this file: " + (err.strip().splitlines() or ["unknown error"])[-1][:300])
    on_progress(1.0)


def extract_cover(src: Path, dest: Path, seek: float = 0) -> bool:
    """Save embedded cover art, or a video frame at `seek` seconds, as JPEG."""
    cmd = [ffmpeg_path(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-protocol_whitelist", "file",
           *(["-ss", f"{seek:.2f}"] if seek else []), "-i", str(src), "-map", "0:v:0", "-frames:v", "1", "-vf", "scale='min(600,iw)':-2", str(dest)]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0 and dest.exists()
    except subprocess.TimeoutExpired:
        return False


def make_preview(src: Path, dest: Path) -> None:
    """Browser-friendly AAC preview for formats some browsers cannot play (AIFF, Opus on Safari...)."""
    cmd = [ffmpeg_path(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-protocol_whitelist", "file",
           "-i", str(src), "-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "192k", str(dest)]
    subprocess.run(cmd, capture_output=True, timeout=600, check=True)


def describe_output(path: Path) -> dict:
    """Independent post-conversion check: what is actually in the file."""
    info = probe(path)
    a = info.audio
    return {
        "codec": a.codec,
        "sample_rate": a.sample_rate,
        "channels": a.channels,
        "channel_layout": a.channel_layout,
        "bit_depth": a.bits,
        "bit_rate": a.bit_rate,
        "duration": info.duration,
        "size": path.stat().st_size,
        "lossy": a.lossy,
    }
