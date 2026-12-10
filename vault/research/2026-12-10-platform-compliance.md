---
title: Platform compliance
date: 2026-12-10
tags: [research, legal, compliance]
---

# Platform compliance

Not legal advice. This records what was found and what the code does about it.

## What the platforms say (REPORTED, see sources in [technical research](2026-12-10-technical-research.md))
- **YouTube Terms of Service:** content is for personal, non-commercial viewing. Downloading is limited to what YouTube expressly authorizes or the rights holder permits. The official routes are YouTube Studio downloads of your own uploads, and Premium offline viewing, which stays inside YouTube's app and gives you no file. Creative Commons videos have no download button, but their license allows reuse.
- **Spotify, Apple Music, TIDAL, Deezer and others:** DRM-protected. Their terms forbid ripping.
- **Hosting providers:** some (for example Railway) reportedly disallow YouTube-downloader apps.

## What CueReady does (VERIFIED in code and tests)
1. **Explicit authorization.** Link conversions require the checkbox "I own this media or have permission to download it." The server refuses link jobs without `authorized: true` (`tests/test_api.py::test_authorization_is_required`).
2. **No DRM circumvention.** It refuses links to known DRM services (`retrieval.DRM_SERVICES`, `test_drm_services_refused`). yt-dlp also refuses DRM formats, and the user gets a plain explanation.
3. **No accounts or cookies.** No login cookies or age-gate bypass. Private and members-only videos are reported as unavailable.
4. **Local and personal by default.** It binds to 127.0.0.1. Phone access needs a token or a private tailnet. It is not a public service.
5. **License shown when the source states one.** For example, YouTube's Creative Commons label is added to the conversion notes.

## Open for the founder
- **Is yt-dlp retrieval acceptable for your own use?** Recommendation: yes, but only for media you own, have permission for, or that is Creative Commons. Never for a public site. Note that the Transcriber and Transposer chose screen recording as their "no download" path (see [Music Central Intel link](../music-central-intel.md)).
- **A public release** would need: no link retrieval (uploads only), or a legal review first.

Related: [Decisions](../decisions/decisions-log.md) · [Council review](../council/2026-12-10-council-review.md)
