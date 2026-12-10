---
title: MVP milestone report
date: 2026-12-10
tags: [progress, report]
---

# MVP milestone report (2026-12-10)

**Branch:** `claude/determined-tesla-fz5yt2` on Medalfase/Youtube-to-Wav-Converter. **Estimated completion:** MVP about 90%. The remaining 10% is the YouTube test on the Mac and a first run on macOS.

## Completed (VERIFIED)
- Local server (FastAPI + FFmpeg) and a dark, responsive PWA, with the features in the [README](../../README.md).
- **75 automated tests pass** (61 at first build, plus 14 for the review findings) (`python3 -m pytest -q`). They cover presets and validity, filenames, every output format and bit depth, dither, bit-exact 16→16, mono/stereo levels, Original stream copy, AC-3→FLAC fallback, video extraction, cover art and tags, playlist refusal, the API, authorization, DRM refusal, SSRF blocking, upload limits, token auth, Host and Origin checks, CSP, re-convert, delete and TTL cleanup.
- **Browser end-to-end test** (`scripts/e2e_browser.js`, Chromium). Each step matches the founder's success definition:
  1. Uploaded a self-made video (AAC, 44.1 kHz) and chose the QLab preset. The preview played. Downloaded `CueReady Test Ensemble - Overture.wav`.
  2. Pasted a direct link to a self-made 96 kHz/24-bit mono FLAC, with the QLab preset. The preview played. Downloaded `CueReady Lab - Tuning A440.wav`.
  3. History showed both entries. No console errors. The desktop and iPhone 14 layouts were checked with screenshots.
- **Independent inspection** (`scripts/verify_audio.py`: header parser plus libsndfile, no FFmpeg). Both files are RIFF PCM, 48000 Hz, 24-bit, 2 channels, with the right durations. Content was preserved: dominant frequency 440.0 Hz and 220.0 Hz, as generated.

## Not done / blockers
- **YouTube retrieval was not tested.** This cloud session's network blocks youtube.com, archive.org, Wikimedia and Spotify. The code path is yt-dlp 2026.12.06 with the generic extractor off. It has to be tested on the Mac, from the home network, with Deno installed.
- **Not run on macOS yet.** `start.sh` was checked on Linux only.
- **Independent security and audio code review:** done; see below.

## Independent review (security + audio), applied
A separate agent reviewed the code and confirmed nine findings by reproduction. All nine are fixed, each with a regression test. After the fixes, the browser end-to-end test and the independent WAV inspection passed again.

| # | Finding | Severity | Fix |
|---|---|---|---|
| 1 | Sources above 0 dBFS (float, or Opus/AAC decodes) were silently clipped by integer outputs, including the QLab preset. The notes wrongly said "exactly". | High | The peak is measured in float; when needed the level is lowered to −0.1 dBFS, with a note. 32-bit float keeps the level. |
| 2 | The recommended Tailscale Serve setup had no token. | Medium | A token always exists and is kept across restarts. Only the Mac's own browser is exempt. Proxy headers and non-localhost hosts require the token. |
| 3 | A page on any `*.ts.net` site could send POST requests (CSRF). | Med-low | `Origin` must equal `Host`. The `testserver` test allowance was removed from production. |
| 4 | SSRF: 100.64/10 (Tailscale) counted as public; DNS rebinding gap. | Med-low | `ip.is_global`, and the address actually connected to is checked. |
| 5 | AIFF over 4 GB wrote a corrupt header. | Med-low | Refused with advice (WAV with RF64, or FLAC). |
| 6 | Preview could serve a half-written file. | Low-med | Temporary file + atomic rename, one encoder per job. |
| 7 | 16-bit mono mixdown was rounded before dither, so the note was wrong. | Low | Mixing and gain run in float. |
| 8 | MP3: 22.05 kHz gave 160 kbps; 37.8 kHz failed; 5.1 downmixed without a note. | Low | Rates snapped to MP3/AAC-valid values; stereo downmix with a note. |
| 9 | Original: 8-bit AIFF failed; label said "32f-bit"; DTS-HD MA was treated as lossy. | Low | Fixed. |

Also added: at most 4 uploads at once and a free-disk check. Not changed: remote thumbnails still load from the source's image server, which sees your IP, the same server CueReady already contacted.

## Council findings
See [Council review](../council/2026-12-10-council-review.md). It recommended option A (80/100). Every security must-do except the launchd autostart is implemented.

## Decisions waiting for the founder
F-1 to F-5 in [Decisions](../decisions/decisions-log.md). The main one is F-1: yt-dlp for your own authorized media, personal use only.

## How to try it on the Mac
```bash
brew install ffmpeg deno python@3.12
```
```bash
git clone -b claude/determined-tesla-fz5yt2 https://github.com/Medalfase/Youtube-to-Wav-Converter.git ~/Projects/Youtube-to-Wav-Converter
```
```bash
cd ~/Projects/Youtube-to-Wav-Converter && ./start.sh
```

Related: [Roadmap](../roadmap.md) · [Technical research](../research/2026-12-10-technical-research.md)
