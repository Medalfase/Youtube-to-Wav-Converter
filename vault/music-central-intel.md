---
title: Music Central Intel link
date: 2026-12-10
tags: [integration, music-central-intel]
---

# Music Central Intel link

CueReady is connected to Gus's second brain, [Medalfase/Music-Central-Intel](https://github.com/Medalfase/Music-Central-Intel) (branch `main`), as the project card `projects/cueready/README.md`. The repository's `CLAUDE.md` carries the "connect" block, so a future session only needs to hear "connect".

## Integration evaluation (VERIFIED by reading the vault on 2026-12-10)
- **What Music Central Intel is today:** an Obsidian vault plus a feedback-hub prototype for transcription corrections. **It has no shared audio-processing, metadata or conversion code to reuse.**
- **Shared standards rule 7:** products stay independent; link knowledge, not code or data, unless Gus approves. CueReady follows this and imports nothing from other projects.
- **Cross-project knowledge:**
  - The Transcriber and Transposer import from YouTube by screen recording, as a "no download" compliant path. CueReady instead downloads only authorized media through yt-dlp. These are different policies, and Gus should confirm F-1.
  - CueReady could become the *audio intake* step for other music apps (for example, convert to a known WAV format before transcription). PROPOSAL only.
- **Not added:** AI features or a feedback hub. The brief says not to add AI features or dependencies just because this belongs to the music ecosystem.

Related: [Decisions](decisions/decisions-log.md) · [Vault home](README.md)
