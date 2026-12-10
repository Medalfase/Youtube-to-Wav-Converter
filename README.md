# CueReady

Audio for the show, ready in one step. Paste a link you're authorized to download, or drop audio/video files; pick a preset such as **QLab (WAV · 48 kHz · 24-bit · stereo)**; preview; download.

Runs on your own Mac. No accounts, no ads, no paid services. Local files convert fully offline.

## Start on the Mac

One-time setup (free, with [Homebrew](https://brew.sh)):

```bash
brew install ffmpeg deno python@3.12
```

Then, in this folder:

```bash
./start.sh
```

Or double-click `CueReady.command` in Finder. The first run creates a private Python environment (about a minute). Your browser then opens at `http://127.0.0.1:8765`.

| Command | What it does |
|---|---|
| `./start.sh` | Start on this Mac only |
| `./start.sh --lan` | Also reachable from your phone on the same Wi-Fi (prints a link with an access token, and a QR code) |
| `./start.sh --update` | Update yt-dlp. Do this when YouTube links stop working. |
| `./start.sh --check` | Show the Python, FFmpeg, yt-dlp and Deno versions |
| `./start.sh --allow-private-urls` | Allow links to your own network, such as a NAS |

### Phone, securely (recommended)

Install the free [Tailscale](https://tailscale.com) on the Mac and the phone, then:

```bash
tailscale serve --bg 8765
```

The first time, open the link CueReady prints in Terminal (`https://<your-mac>.<tailnet>.ts.net/?token=…`) on the phone. The token is remembered (it is kept in `~/Library/Caches/CueReady/access-token`), and the connection is encrypted and private to your devices. Then use *Add to Home Screen* to install it as an app. Use `serve`, never `funnel`, which is public.

Only the Mac's own browser at `http://127.0.0.1:8765` skips the token. Every other route, including Tailscale and Wi-Fi, needs it.

## What it does

- **Inputs:**
  - Links to sites yt-dlp supports (YouTube, Vimeo, SoundCloud, Bandcamp, …), only with your confirmation that you're authorized.
  - Direct links to media files.
  - Uploads of any audio or video FFmpeg can read. Batch: several links (one per line) or several files.
- **Outputs:**
  - WAV, AIFF, FLAC, MP3, M4A, or **Original** (the source stream copied with no re-encode).
  - 44.1 / 48 / 96 kHz or the source rate; 16 / 24 / 32-bit float; mono, stereo or the source layout.
- **Presets:** QLab · Pro Tools (keeps mono as mono) · Standard WAV (44.1/16, TPDF dither) · MP3 320 · Original.
- **Every result shows:**
  - The actual output format, rate, depth, channels, duration and size, read back from the written file.
  - The source's specs.
  - Plain notes on what the conversion can't improve, for example "upsampling adds no detail" or "the source was lossy".
- **Also:** title, artist and artwork; clean filenames (`Artist - Title.wav`); a preview player; "convert again" with another preset without downloading again; history kept on your device; temporary files deleted after 6 hours.

## What it won't do

It won't circumvent DRM. Spotify, Apple Music, TIDAL and other DRM services are refused with an explanation. It doesn't sign in to accounts or bypass age and member restrictions. Only download media you own, have permission for, or that is licensed for reuse (for example Creative Commons). YouTube's terms limit downloading; see [the compliance note](vault/research/2026-12-10-platform-compliance.md).

## Verify a file independently

```bash
python3 scripts/verify_audio.py "Artist - Title.wav" --expect-rate 48000 --expect-bits 24 --expect-channels 2
```

The script reads the WAV/AIFF header with the Python standard library (not FFmpeg). With `pip install soundfile numpy` it also decodes the audio to report peak level and the dominant frequency.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest -q
```

```bash
node scripts/e2e_browser.js http://127.0.0.1:8765/ some-video.mp4 http://host/some-file.flac /tmp/out
```

Project notes (an Obsidian vault): [vault/README.md](vault/README.md).
