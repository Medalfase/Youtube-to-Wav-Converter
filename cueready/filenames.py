"""Clean, recognizable output filenames (e.g. "Artist - Title.wav")."""
from __future__ import annotations

import re
import unicodedata

# Upload-site clutter that does not belong in a cue name.
_NOISE = re.compile(
    r"""\s*[\(\[]\s*(
        official\s*(music\s*)?(video|audio|lyric\s*video|visualizer|clip)?(\s*(hd|4k|remaster(ed)?))?
      | (music|lyric|lyrics)\s*video
      | lyrics?
      | audio
      | visuali[sz]er
      | (hd|hq|4k|1080p|720p)(\s*(remaster(ed)?|video|audio))?
      | remaster(ed)?\s*(in\s*)?(hd|4k)?
      | explicit
      | free\s*download
    )\s*[\)\]]""",
    re.IGNORECASE | re.VERBOSE,
)
_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")


def clean_title(title: str) -> str:
    title = unicodedata.normalize("NFC", title or "")
    title = _NOISE.sub("", title)
    title = title.replace("｜", "-").replace("|", "-")
    title = _SPACES.sub(" ", title).strip(" -_.")
    return title


def build_filename(title: str | None, artist: str | None, extension: str, fallback: str = "audio") -> str:
    """Return a filesystem-safe name. The artist is added only if the title lacks it."""
    t = clean_title(title or "")
    a = clean_title(artist or "")
    a = re.sub(r"\s*-\s*topic$", "", a, flags=re.IGNORECASE)  # YouTube auto-generated channels
    a = re.sub(r"vevo$", "", a, flags=re.IGNORECASE).strip()
    # A title like "Artist - Song" already names the artist.
    if a and t and a.lower() not in t.lower() and " - " not in t:
        name = f"{a} - {t}"
    else:
        name = t or a or fallback
    name = _ILLEGAL.sub("", name)
    name = _SPACES.sub(" ", name).strip(" .")
    if name.startswith("."):
        name = name.lstrip(".")
    name = name[:120].rstrip(" .-") or fallback
    return f"{name}.{extension}"


def ascii_fallback(filename: str) -> str:
    """ASCII-only variant for the legacy Content-Disposition filename parameter."""
    s = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode()
    s = re.sub(r'[^A-Za-z0-9 ._()\-]', "", s).strip() or "audio"
    return s
