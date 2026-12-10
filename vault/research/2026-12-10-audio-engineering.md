---
title: Audio engineering notes
date: 2026-12-10
tags: [research, audio]
---

# Audio engineering notes

## Presets (code: `cueready/presets.py`)
| Preset | Output | Why |
|---|---|---|
| QLab | WAV · 48 kHz · 24-bit · **stereo** | QLab's native rate in show systems; stereo so every cue has the same channel layout. |
| Pro Tools | WAV · 48 kHz · 24-bit · **source channels** | Mono stays mono, so a dialogue or SFX clip isn't doubled into a stereo track. This keeps it from duplicating the QLab preset (a Council finding). |
| Standard WAV | WAV · 44.1 kHz · 16-bit, TPDF dither | CD-style delivery. |
| MP3 320 | MP3 · 320 kbps CBR | Rate capped at 48 kHz, the MP3 limit. |
| Original | Stream copy, no re-encode | Opus→`.opus`, AAC→`.m4a`, MP3, FLAC, PCM→WAV/AIFF. Codecs with no standalone container (AC-3, DTS, WMA) are saved as lossless FLAC, and the notes say so. |

## Honesty rules (enforced by notes on every result)
- **Upsampling** (44.1→48, 48→96): "does not add any detail that was not in the source."
- **Bit-depth increase** (16→24): "the resolution is still that of the 16-bit source."
- **Lossy source to lossless output:** "holds that audio exactly, but cannot restore detail the source had already discarded."
- **Lossy to lossy:** "costs a little more quality; choose Original to keep the source stream as-is."
- **Mono to stereo:** "it is still mono content."
- The result card shows the **source** codec, rate and depth next to the **output** values, and the output values come from an independent ffprobe read of the written file, not from the requested settings.

## Processing chain
`[aformat=flt → volume (headroom) → pan (channel changes)] → aresample(soxr, precision 28, osr, osf[, TPDF dither]) → encoder`. Every filter string is a fixed literal or a number we format ourselves; no user text reaches `-af`.

- **Headroom (review fix).**
  - Lossy decodes (Opus, AAC) and float sources can peak above 0 dBFS. Before writing an integer format (16- or 24-bit WAV, AIFF or FLAC, or the FLAC fallback in Original), CueReady measures the true sample peak in floating point (`astats`).
  - If the peak is above −0.1 dBFS, it lowers the level just enough and says so in a note ("The source peaks at +1.9 dBFS…").
  - 32-bit float output keeps the original level untouched.
- **Float processing.** Mixing and gain run in float, so a 16-bit stereo → mono mixdown keeps the extra half bit and gets real dither.
- **Lossy rates.** MP3 only uses 32/44.1/48 kHz, which 320 kbps needs; AAC only uses standard rates. Other rates are resampled, with a note. MP3 mixes surround down to stereo, with a note.
- **AIFF size.** AIFF can't exceed 4 GB; such jobs are refused with advice to use WAV (RF64) or FLAC.

- Dither only when going to 16-bit, and not when the source is already exact 16-bit PCM at the same rate and channel count. That case is bit-exact (`test_16bit_source_to_16bit_is_bit_exact`).
- 24-bit output is written through `osf=s32`, as `pcm_s24le` expects.
- WAV uses `-rf64 auto`, so outputs over 4 GB become RF64 instead of corrupting.

## Known limits
- AAC sources gain a few milliseconds of encoder padding at the end (8.000 s → 8.011 s in testing). That comes from the source file, not from CueReady.
- No loudness normalization or trimming yet; see the [roadmap](../roadmap.md).

Related: [Technical research](2026-12-10-technical-research.md) · [Architecture](../architecture/architecture.md)
