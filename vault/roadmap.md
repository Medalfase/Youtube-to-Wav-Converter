---
title: Roadmap
date: 2026-12-10
tags: [roadmap]
---

# Roadmap

## Next (needs the Mac)
1. Run `./start.sh` on the MacBook. Convert one YouTube video you own or that is Creative Commons with the QLab preset, then drag the WAV into QLab. (This is the one part of the success test not yet done.)
2. Tailscale Serve for the phone; install the PWA.

## Soon (PROPOSAL)
- "Download all" as a ZIP for batches.
- Peak and loudness readout (EBU R128 LUFS, true peak) on each result. Optional normalization to a target such as −23 LUFS for theater playback.
- Trim leading and trailing silence (off by default).
- Playlist expansion into a batch, with a confirmation step.
- launchd agent to start at login.
- Store the configured sample rate per QLab workspace (48 or 96 kHz) as a custom preset.

## Later
- Spotify metadata → find a legal source: show the track's details, then search Bandcamp or another purchase or Creative Commons source the user picks. No automatic downloading.
- Uploads-only public web version (ffmpeg.wasm), only after a legal review (F-4).

Related: [Decisions](decisions/decisions-log.md) · [MVP milestone](progress/2026-12-10-mvp-milestone.md)
