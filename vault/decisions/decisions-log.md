---
title: Decisions
date: 2026-12-10
tags: [decisions]
---

# Decisions

## Made by Claude under the founder's autonomous-execution authorization (reversible)
| # | Decision | Why |
|---|---|---|
| A-1 | Local Python server (FastAPI + native FFmpeg), vanilla-JS PWA front end | Council: 80/100 against 40 for the browser-only option. Full speed, true 96 kHz, $0, offline for local files. |
| A-2 | yt-dlp for links, with the generic extractor off and authorization required | Covers YouTube and other supported sites without creating an SSRF hole. |
| A-3 | No Spotify download; refuse DRM services; Spotify oEmbed for metadata only | DRM; terms; the Feb 2026 API changes need Premium and allow 5 users. |
| A-4 | Pro Tools preset keeps the source channels; QLab forces stereo | Keeps the two presets distinct, as the Council asked. |
| A-5 | History is kept in browser localStorage, never on the server | Privacy; no database needed. |
| A-6 | Working name "CueReady" | It's original, not like Audioforges, and fits QLab cues. **Renaming is easy; your call.** |
| A-7 | No shared code with Music Central Intel | Its shared standards say products stay independent. Link knowledge only. |

## Waiting for the founder (recommendation in bold)
| # | Question | Recommendation |
|---|---|---|
| F-1 | Use yt-dlp YouTube retrieval for your own authorized media? | **Yes, personal use only, on your Mac.** |
| F-2 | Keep the name "CueReady"? | **Keep it for now**; rename before any public release. |
| F-3 | Phone access method | **Tailscale Serve (free, HTTPS, private).** |
| F-4 | Public website later? | **Uploads-only version, after a legal review.** No link retrieval in public. |
| F-5 | Install Deno and Python 3.12 with Homebrew on the Mac (free) | **Yes**: `brew install ffmpeg deno python@3.12`. |

Related: [Council review](../council/2026-12-10-council-review.md) · [Platform compliance](../research/2026-12-10-platform-compliance.md)
