#!/usr/bin/env python3
"""Independent audio-file inspector (does NOT use FFmpeg).

Reads WAV / RF64 / AIFF / AIFF-C headers directly with the Python standard
library, and, when the `soundfile` package (libsndfile) is installed, decodes
the samples to report peak level and the dominant frequency.

Usage:  python3 scripts/verify_audio.py FILE [--expect-rate 48000 --expect-bits 24 --expect-channels 2]
Exit code 0 = file parsed and matches every expectation given.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path

WAVE_FORMATS = {1: "pcm", 3: "float", 0xFFFE: "extensible"}


def _ext80_to_float(b: bytes) -> float:
    """AIFF sample rates are 80-bit IEEE extended floats."""
    exp, mant = struct.unpack(">HQ", b)
    sign = -1 if exp & 0x8000 else 1
    exp &= 0x7FFF
    if exp == 0 and mant == 0:
        return 0.0
    return sign * mant * 2.0 ** (exp - 16383 - 63)


def parse_wav(data: bytes) -> dict:
    riff = data[:4]
    if riff not in (b"RIFF", b"RF64") or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    pos, info, data_size, ds64_data = 12, {}, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"ds64":
            ds64_data = struct.unpack("<Q", body[8:16])[0]
        elif cid == b"fmt ":
            tag, ch, rate, _brate, align, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 40:
                tag = struct.unpack("<H", body[24:26])[0]  # SubFormat GUID starts with the real tag
            info = {"container": riff.decode(), "encoding": WAVE_FORMATS.get(tag, f"0x{tag:x}"),
                    "channels": ch, "sample_rate": rate, "bits": bits, "block_align": align}
        elif cid == b"data":
            data_size = ds64_data if (size == 0xFFFFFFFF and ds64_data) else size
            break
        pos += 8 + size + (size & 1)
    if not info or data_size is None:
        raise ValueError("WAV is missing its fmt or data chunk")
    frames = data_size // info["block_align"]
    info.update(frames=frames, duration=frames / info["sample_rate"])
    return info


def parse_aiff(data: bytes) -> dict:
    if data[:4] != b"FORM" or data[8:12] not in (b"AIFF", b"AIFC"):
        raise ValueError("not an AIFF file")
    pos, info = 12, {}
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"COMM":
            ch, frames, bits = struct.unpack(">hIh", body[:8])
            rate = _ext80_to_float(body[8:18])
            comp = body[18:22].decode("latin-1") if len(body) >= 22 else "NONE"
            info = {"container": data[8:12].decode(), "encoding": "float" if comp.lower() == "fl32" else "pcm",
                    "compression": comp, "channels": ch, "sample_rate": int(rate), "bits": bits,
                    "frames": frames, "duration": frames / rate if rate else 0}
            break
        pos += 8 + size + (size & 1)
    if not info:
        raise ValueError("AIFF is missing its COMM chunk")
    return info


def analyse_samples(path: Path) -> dict:
    try:
        import numpy as np
        import soundfile as sf
    except ImportError:
        return {"decoded": False}
    x, rate = sf.read(str(path), dtype="float64", always_2d=True)
    peak = float(np.abs(x).max()) if x.size else 0.0
    mono = x.mean(axis=1)
    n = min(len(mono), rate * 2)
    seg = mono[:n] * np.hanning(n) if n else mono
    spectrum = np.abs(np.fft.rfft(seg)) if n else np.array([0.0])
    dominant = float(np.argmax(spectrum[1:]) + 1) * rate / n if n > 1 else 0.0
    rms = float(np.sqrt((x ** 2).mean())) if x.size else 0.0
    return {
        "decoded": True,
        "decoder": f"libsndfile {sf.__libsndfile_version__}",
        "peak_dbfs": round(20 * math.log10(peak), 2) if peak > 0 else None,
        "rms_dbfs": round(20 * math.log10(rms), 2) if rms > 0 else None,
        "dominant_hz": round(dominant, 1),
        "channel_peaks": [round(float(v), 6) for v in np.abs(x).max(axis=0)],
        "silent": peak == 0.0,
    }


def inspect(path: Path) -> dict:
    head = path.read_bytes() if path.stat().st_size < 64 * 2**20 else path.open("rb").read(1 << 20)
    if head[:4] in (b"RIFF", b"RF64"):
        info = parse_wav(head)
    elif head[:4] == b"FORM":
        info = parse_aiff(head)
    else:
        info = {"container": "other"}
    info["file"] = str(path)
    info["size"] = path.stat().st_size
    info.update(analyse_samples(path))
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--expect-rate", type=int)
    ap.add_argument("--expect-bits", type=int)
    ap.add_argument("--expect-channels", type=int)
    ap.add_argument("--expect-encoding", choices=["pcm", "float"])
    a = ap.parse_args()
    info = inspect(a.file)
    problems = []
    for key, want in (("sample_rate", a.expect_rate), ("bits", a.expect_bits),
                      ("channels", a.expect_channels), ("encoding", a.expect_encoding)):
        if want is not None and info.get(key) != want:
            problems.append(f"{key}: expected {want}, found {info.get(key)}")
    if info.get("silent"):
        problems.append("file is silent")
    info["ok"] = not problems
    info["problems"] = problems
    print(json.dumps(info, indent=2))
    return 0 if info["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
