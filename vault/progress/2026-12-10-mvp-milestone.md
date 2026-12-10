---
title: MVP milestone report
date: 2026-12-10
tags: [progress, report]
---

# MVP milestone report (2026-12-10)

**Branch:** `claude/determined-tesla-fz5yt2` on Medalfase/Youtube-to-Wav-Converter. **Estimated completion:** MVP about 85%. The remaining 15% is the YouTube test on the Mac and the independent review fixes.

## Completed (VERIFIED)
- Local server (FastAPI + FFmpeg) and a dark, responsive PWA, with the features in the [README](../../README.md).
- **61 automated tests pass** (`python3 -m pytest -q`). They cover presets and validity, filenames, every output format and bit depth, dither, bit-exact 16→16, mono/stereo levels, Original stream copy, AC-3→FLAC fallback, video extraction, cover art and tags, playlist refusal, the API, authorization, DRM refusal, SSRF blocking, upload limits, token auth, Host and Origin checks, CSP, re-convert, delete and TTL cleanup.
- **Browser end-to-end test** (`scripts/e2e_browser.js`, Chromium). Each step matches the founder's success definition:
  1. Uploaded a self-made video (AAC, 44.1 kHz) and chose the QLab preset. The preview played. Downloaded `CueReady Test Ensemble - Overture.wav`.
  2. Pasted a direct link to a self-made 96 kHz/24-bit mono FLAC, with the QLab preset. The preview played. Downloaded `CueReady Lab - Tuning A440.wav`.
  3. History showed both entries. No console errors. The desktop and iPhone 14 layouts were checked with screenshots.
- **Independent inspection** (`scripts/verify_audio.py`: header parser plus libsndfile, no FFmpeg). Both files are RIFF PCM, 48000 Hz, 24-bit, 2 channels, with the right durations. Content was preserved: dominant frequency 440.0 Hz and 220.0 Hz, as generated.

## Not done / blockers
- **YouTube retrieval was not tested.** This cloud session's network blocks youtube.com, archive.org, Wikimedia and Spotify. The code path is yt-dlp 2026.12.06 with the generic extractor off. It has to be tested on the Mac, from the home network, with Deno installed.
- **Not run on macOS yet.** `start.sh` was checked on Linux only.
- **Independent security and audio code review:** still running when the founder left. Its findings will be applied in a follow-up commit, or be listed in the next update.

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
