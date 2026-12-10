---
title: Architecture
date: 2026-12-10
tags: [architecture]
---

# Architecture

```
Browser / PWA (web/)            Local server on the Mac (cueready/)                  Disk
───────────────────             ─────────────────────────────────────                ────
paste link / drop file ──POST──▶ server.py  Host+Origin check, token, CSP
                                   │  validate options (presets.py)
                                   ▼
                                 jobs.py    worker pool (2), per-job UUID folder ──▶ ~/Library/Caches/CueReady/jobs/<id>/
                                   │ url:    retrieval.py  direct file (httpx, SSRF-checked)
                                   │                       or yt-dlp (no generic extractor)
                                   │ probe:  audio.probe   ffprobe JSON, refuse playlists
                                   │ plan:   audio.plan_conversion  argv list + honest notes
                                   │ run:    audio.run_ffmpeg  -progress pipe:1
                                   │ verify: audio.describe_output  ffprobe of the result
poll /api/jobs/<id> every 400 ms ◀─┘
<audio> preview (range requests), Download (Content-Disposition), History (localStorage)
```

## Modules
| File | Responsibility |
|---|---|
| `cueready/presets.py` | Format, rate, depth and channel tables; presets; the validity rules (FLAC has no 32-bit float, MP3 tops out at 48 kHz, lossy formats take no bit depth). |
| `cueready/audio.py` | ffprobe, the conversion planner, the FFmpeg runner, cover and preview extraction. |
| `cueready/retrieval.py` | URL checks (scheme, credentials, private IPs), the DRM-service list, the direct fetcher, yt-dlp, Spotify oEmbed. |
| `cueready/jobs.py` | Job lifecycle, cancel, re-convert from the cached source, cleanup when the time limit passes. |
| `cueready/server.py` | HTTP API, security middleware, static web app, service worker. |
| `cueready/filenames.py` | `Artist - Title.ext`, with upload clutter such as "(Official Video)" removed. |
| `web/` | Vanilla JS single page, dark UI, PWA manifest and service worker. |
| `scripts/verify_audio.py` | Independent WAV/AIFF header parser plus libsndfile analysis (no FFmpeg). |
| `scripts/e2e_browser.js` | Playwright run of the full workflow. |

## API
`GET /api/presets` · `GET /api/health` · `POST /api/jobs/url {urls, preset|options, authorized}` · `POST /api/jobs/upload?filename&preset&options` (raw body) · `GET /api/jobs[/<id>]` · `POST /api/jobs/<id>/cancel` · `POST /api/jobs/<id>/reconvert` · `DELETE /api/jobs/<id>` · `GET /api/jobs/<id>/{download,audio,preview,artwork}`

## Security model
- **Network exposure.** It binds to 127.0.0.1 by default. `--lan` binds to all interfaces and generates a random token. The token is accepted once through `?token=`, then kept in an HttpOnly, SameSite=Strict cookie and compared in constant time.
- **DNS rebinding.** Requests are refused unless the `Host` header is localhost, one of this Mac's names or addresses, `*.ts.net`, or a configured name.
- **Cross-site requests.** State-changing requests with a foreign `Origin` header are refused.
- **SSRF.**
  - Only http and https links are accepted. Links with embedded credentials are refused.
  - Private, loopback, link-local and reserved addresses are refused unless `--allow-private-urls` is set.
  - Every redirect is checked again.
  - yt-dlp's generic extractor is off.
  - Known gap: the address is checked when the link is submitted, so a DNS answer that changes between the check and the fetch (TOCTOU) can still slip through.
- **Crafted media.**
  - ffprobe runs first.
  - HLS, concat, DASH and image2 containers are refused.
  - FFmpeg runs with `-protocol_whitelist file,pipe`.
  - FFmpeg is called with argument lists only, never a shell. Filter strings are fixed literals.
- **Files.**
  - Job IDs are 32 hex characters and are validated before use.
  - Files are opened only inside the job's own folder, under internal names.
  - The human-readable name appears only in `Content-Disposition`.
  - Uploads are streamed to disk with a size limit, and a partial upload is deleted.
- **Browser.**
  - A strict Content Security Policy (no inline script, no third-party connections).
  - All remote titles are rendered with `textContent`.
  - `X-Frame-Options: DENY` and `nosniff`.

## Phone access
- **Same Wi-Fi:** `./start.sh --lan` prints a link with the token and a QR code. Plain HTTP, so the PWA can't be installed that way.
- **Recommended:** install Tailscale, which is free, on the Mac and the phone, then run `tailscale serve --bg 8765`. That gives HTTPS at `https://<mac>.<tailnet>.ts.net`, private to your devices, and lets you install the PWA. Use Serve, never Funnel, which is public.

Related: [Technical research](../research/2026-12-10-technical-research.md) · [Decisions](../decisions/decisions-log.md)
