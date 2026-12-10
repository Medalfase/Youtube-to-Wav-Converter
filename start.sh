#!/usr/bin/env bash
# CueReady launcher for macOS (also works on Linux).
#   ./start.sh            start on this computer only, opens the browser
#   ./start.sh --lan      also reachable from your phone on the same Wi-Fi (token protected)
#   ./start.sh --update   update yt-dlp (do this when YouTube links stop working)
#   ./start.sh --check    check dependencies only
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '  %s\n' "$*"; }

find_python() {
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      command -v "$c"; return 0
    fi
  done
  return 1
}

PY=$(find_python) || { say "CueReady needs Python 3.11 or newer. Install it with:  brew install python@3.12"; exit 1; }
command -v ffmpeg >/dev/null 2>&1 || { say "FFmpeg is missing. Install it with:  brew install ffmpeg"; exit 1; }
if ! command -v deno >/dev/null 2>&1; then
  say "Note: Deno is not installed. Uploads and direct links work, but YouTube links need it:  brew install deno"
fi

if [ ! -x .venv/bin/python ]; then
  say "First run: creating a private Python environment in .venv (one time, ~1 minute)…"
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
fi

case "${1:-}" in
  --update)
    .venv/bin/python -m pip install --quiet --upgrade -r requirements.txt
    say "Updated. yt-dlp $(.venv/bin/python -c 'import yt_dlp.version as v; print(v.__version__)')"
    exit 0 ;;
  --check)
    say "Python: $(.venv/bin/python --version)"
    say "FFmpeg: $(ffmpeg -version | head -1)"
    say "yt-dlp: $(.venv/bin/python -c 'import yt_dlp.version as v; print(v.__version__)')"
    say "Deno:   $(command -v deno >/dev/null 2>&1 && deno --version | head -1 || echo 'not installed')"
    exit 0 ;;
esac

exec .venv/bin/python -m cueready "$@"
