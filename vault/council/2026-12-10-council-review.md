---
title: Council review
date: 2026-12-10
tags: [council, decisions]
---

# Council review (2026-12-10)

Two background agents ran.

- **Decision Council.** A quick panel with three viewpoints: Optimist, Pessimist and Pragmatist. The Chair wrote all three itself in one pass, because it had no tool to run separate advisors. Treat the agreement as a weaker check than a full council.
- **Compliance and hosting research.** A separate agent with web sources, summarised in the [technical research](../research/2026-12-10-technical-research.md).
- **Independent code review.** Security and audio. Nine confirmed findings, all fixed; see the [milestone report](../progress/2026-12-10-mvp-milestone.md#independent-review-security--audio-applied). The review found that two Council items were weaker than first built: the token was missing behind Tailscale Serve, and the Origin check was too loose.

## Scores
| Option | Optimist | Pessimist | Pragmatist | Average |
|---|---|---|---|---|
| A: local FastAPI + FFmpeg + yt-dlp, PWA | 85 | 72 | 82 | **80** |
| B: browser-only ffmpeg.wasm | 45 | 40 | 35 | 40 |
| C: native macOS or Electron | 60 | 50 | 48 | 53 |
| D: hybrid A + wasm fallback | 78 | 55 | 60 | 64 |

The Council's confidence was 72/100. Its estimate is a 65% chance that YouTube retrieval needs maintenance every few months; that would be a nuisance, not a failure.

## Findings and what was done
| Council finding | Status |
|---|---|
| Argument-list FFmpeg, fixed filters | Done, tested |
| Refuse crafted playlists, `-protocol_whitelist` | Done, tested (HLS fixture) |
| SSRF: no generic extractor, block private IPs | Done, tested |
| Host/Origin checks, constant-time token | Done, tested; tightened after the independent review |
| Size and job limits, TTL cleanup | Done, tested |
| "Original" = stream copy; lossy and upsampling labels | Done, tested |
| TPDF dither to 16-bit | Done, tested |
| Format validity table | Done, tested |
| QLab and Pro Tools were identical | Fixed (A-4) |
| Pin yt-dlp, document Deno, add an update command | Done (`./start.sh --update`) |
| Tailscale Serve for phone + PWA | Documented |
| Launch automatically at login (launchd) | Not done (roadmap) |

Related: [Decisions](../decisions/decisions-log.md) · [Architecture](../architecture/architecture.md)
