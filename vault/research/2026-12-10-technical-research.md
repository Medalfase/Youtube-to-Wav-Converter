---
title: Technical research
date: 2026-12-10
tags: [research, architecture]
---

# Technical research (2026-12-10)

Labels: **VERIFIED** = run or read at the source in this session; **REPORTED** = from web research (sources linked); **PROPOSAL** = recommendation.

## FFmpeg for extraction and conversion
- **VERIFIED.** FFmpeg 6.1 handles every input and output format needed here. The encoders used are `pcm_s16le/s24le/f32le` (WAV), `pcm_s16be/s24be/f32be` (AIFF), `flac`, `libmp3lame` and `aac`.
- **VERIFIED.** `libsoxr` is present in both the Ubuntu and Homebrew builds. CueReady uses it for resampling (`resampler=soxr:precision=28`) and falls back to FFmpeg's own resampler if it is missing.
- **VERIFIED.** `-progress pipe:1` gives machine-readable `out_time_us`. Progress = out_time ÷ probed duration.
- **VERIFIED.** FFmpeg's default mono→stereo upmix (`-ac 2`) lowers each channel by 3 dB (0.0625 → 0.0442). CueReady uses an explicit `pan=stereo|c0=c0|c1=c0` instead. Stereo→mono averages the two channels (0.5 each), which cannot clip.
- **VERIFIED.** TPDF dither applied at 16-bit conversion (`aresample=osf=s16:dither_method=triangular`) turns a −100 dBFS tone into symmetric noise. Without dither, truncation gives a biased −1/0 pattern.

## Browser-based versus server-side
- **REPORTED.** ffmpeg.wasm has a hard 2 GB input limit. Its multithreaded core needs COOP/COEP headers and is far slower than native FFmpeg. It also can't fetch YouTube, because browsers block cross-origin requests (CORS). [FAQ](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/main/apps/website/docs/faq.md)
- **PROPOSAL (adopted).** Run a native FFmpeg server on the Mac. It is still "offline" for local files, because the server is the Mac itself. ffmpeg.wasm stays a later option for a public, local-files-only site.

## Authorized media retrieval and YouTube
- **REPORTED.** yt-dlp 2026.12.06 needs an external JavaScript runtime for YouTube. Deno ≥ 2.3 is the default; Node ≥ 22 works with `--js-runtimes node`. pip installs need `yt-dlp[default]` (which adds yt-dlp-ejs). Homebrew's `yt-dlp` formula depends on `deno`. [EJS wiki](https://github.com/yt-dlp/yt-dlp/wiki/EJS)
- **REPORTED.** YouTube blocks datacenter and cloud IP ranges ("Sign in to confirm you're not a bot"), while home connections work. So any cloud hosting is unreliable for YouTube. [PO Token guide](https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide)
- **VERIFIED.** CueReady turns off yt-dlp's catch-all "generic" extractor (`allowed_extractors: ["default", "-generic"]`). yt-dlp then answers "No suitable extractor" for arbitrary pages, and CueReady falls back to its own SSRF-checked direct-file fetcher.
- **BLOCKER (environment).** This cloud session's network blocks youtube.com, so live YouTube retrieval was **not tested**. It must be tested on the Mac.

## Spotify
- **REPORTED.** Spotify audio is DRM-protected, and its terms forbid ripping. Since February 2026, Development Mode apps need the owner to have Premium and allow 5 users. The batch endpoints were removed; `external_ids` (ISRC) was removed and later restored. [Migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
- **PROPOSAL (adopted).** Spotify links are refused with a clear DRM message. Title and art come from the key-free oEmbed endpoint (best effort; not tested here, host blocked). Matching tracks to legally downloadable sources is not in the MVP; see the [roadmap](../roadmap.md).

## Local macOS, self-hosting, free hosting
- **VERIFIED (Linux).** `start.sh` creates a venv, checks for FFmpeg and Deno, and starts the server. On the Mac it needs Python ≥ 3.11 (FastAPI and yt-dlp now require it) from `brew install python@3.12`. **Not yet run on macOS.**
- **REPORTED.** Free hosts are a poor fit:
  - Render free sleeps and has an ephemeral disk.
  - Hugging Face Spaces' free CPU is reportedly unavailable to new accounts.
  - Railway reportedly disallows YouTube downloaders.
  - Oracle's free tier is a datacenter IP.
  - Cloudflare Tunnel has a 100 MB request-body limit on the free plan.
  - Tailscale Serve gives private HTTPS inside your tailnet at no cost.

## Temporary storage and cleanup
- **VERIFIED.** Each job gets a UUID folder under `~/Library/Caches/CueReady/jobs/`. Finished jobs are deleted after 6 hours (configurable) by a cleanup loop that runs every minute. Leftover folders are removed at startup. Cancelled jobs are deleted at once.

## Security, privacy, efficiency
- Covered in [Architecture](../architecture/architecture.md#security-model) with the test evidence in the [milestone report](../progress/2026-12-10-mvp-milestone.md).

Related: [Platform compliance](2026-12-10-platform-compliance.md) · [Audio engineering](2026-12-10-audio-engineering.md) · [Council review](../council/2026-12-10-council-review.md)
