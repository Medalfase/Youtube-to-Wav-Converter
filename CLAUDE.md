# CueReady

Local audio extraction and conversion tool (FastAPI + FFmpeg + yt-dlp, vanilla-JS PWA). Start at [README.md](README.md); design notes live in the Obsidian vault at [vault/README.md](vault/README.md).

- Tests: `python3 -m pytest -q` (needs ffmpeg, `pip install -r requirements-dev.txt`). Browser E2E: `scripts/e2e_browser.js`.
- Never call FFmpeg through a shell or put user text in filter strings; validate every option through `cueready/presets.py`.
- Never add DRM circumvention, account cookies or age-gate bypass. Link retrieval requires the user's authorization flag.
- Quality notes must never present upsampling or bit-depth increases as an improvement.
- Test media must be self-generated (FFmpeg lavfi sources), never copyrighted recordings.

<!-- music-central-intel:start -->
## Music Central Intel: Gus's second brain

Gus keeps a private vault of all his music projects in the GitHub repository `Medalfase/Music-Central-Intel`, branch `main`.

When Gus says **"connect"** (or "connect to central intel"), do this before anything else:

1. Get the vault: attach or clone `Medalfase/Music-Central-Intel` on branch `main`. On the Mac it is usually at `~/Projects/Music-Central-Intel`; run `git pull` there first.
2. Open `PROJECT_PROMPT.md` in the vault and follow prompt A for this project. This project's card is the `projects/<slug>/README.md` whose `repo:` is this repository. If there is none, create one from `templates/project-card.md`.
3. Tell Gus in one line that you are connected and what the card says is next.

Once connected, write the update back before the session ends, as `PROJECT_PROMPT.md` says, and give Gus the commit hash. If the vault cannot be reached, say so; never skip it silently.
<!-- music-central-intel:end -->
