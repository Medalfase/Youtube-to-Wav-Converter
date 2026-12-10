"""Fetching media from a URL the user is authorized to download.

Two paths:
  * direct media files (".../song.wav", or a server that answers audio/* or
    video/*) are streamed with httpx, re-checking every redirect;
  * pages on sites yt-dlp has a dedicated extractor for (YouTube, Vimeo,
    SoundCloud, Bandcamp, ...). yt-dlp's catch-all "generic" extractor is
    disabled, so it cannot be pointed at arbitrary internal pages.

DRM streaming services are refused outright: this tool never circumvents
copy protection. yt-dlp itself also refuses DRM-protected formats.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urljoin, urlparse

import httpx

MEDIA_EXTENSIONS = {
    "wav", "wave", "aif", "aiff", "aifc", "flac", "mp3", "m4a", "aac", "ogg", "oga", "opus", "wma", "alac",
    "mp4", "m4v", "mov", "webm", "mkv", "avi", "caf", "ac3", "mka",
}

# Services whose audio is DRM-protected. Downloading from them would mean
# circumventing protection, which this tool does not do.
DRM_SERVICES = {
    "spotify.com": "Spotify", "music.apple.com": "Apple Music", "tidal.com": "TIDAL",
    "deezer.com": "Deezer", "music.amazon.com": "Amazon Music", "pandora.com": "Pandora",
    "qobuz.com": "Qobuz", "netflix.com": "Netflix", "disneyplus.com": "Disney+",
    "primevideo.com": "Prime Video", "hulu.com": "Hulu", "max.com": "Max",
    "tv.apple.com": "Apple TV+", "music.youtube.com/premium": "YouTube Music Premium",
}

USER_AGENT = "CueReady/0.1 (self-hosted audio converter)"


class RetrievalError(RuntimeError):
    """A user-facing explanation of why a URL could not be retrieved."""


class Cancelled(RuntimeError):
    pass


@dataclass
class Retrieved:
    path: Path
    title: Optional[str] = None
    artist: Optional[str] = None
    thumbnail: Optional[str] = None
    duration: Optional[float] = None
    source: str = "direct"
    webpage_url: Optional[str] = None
    extra: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- URL checks

def drm_service(url: str) -> Optional[str]:
    host = (urlparse(url).hostname or "").lower()
    for domain, name in DRM_SERVICES.items():
        d = domain.split("/")[0]
        if host == d or host.endswith("." + d):
            return name
    return None


def _is_public(ip: ipaddress._BaseAddress) -> bool:
    # is_global excludes private, loopback, link-local, reserved and the
    # 100.64.0.0/10 shared range that Tailscale and carrier NAT use.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def check_url(url: str, allow_private: bool = False) -> str:
    """Validate scheme/host and block requests to internal addresses (SSRF)."""
    url = (url or "").strip()
    if len(url) > 2048:
        raise RetrievalError("That link is too long")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise RetrievalError("Only http:// and https:// links are supported")
    if not parsed.hostname:
        raise RetrievalError("That doesn't look like a complete link")
    if parsed.username or parsed.password:
        raise RetrievalError("Links with embedded usernames or passwords are not accepted")
    if not allow_private:
        try:
            infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror:
            raise RetrievalError(f"Couldn't find the server {parsed.hostname!r}. Check the link or your connection.") from None
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
            if not _is_public(ip):
                raise RetrievalError("Links to local or private network addresses are blocked. "
                                     "To allow them (e.g. a NAS at home), start CueReady with --allow-private-urls.")
    return url


def looks_like_media_file(url: str) -> bool:
    path = urlparse(url).path.lower()
    return "." in path.rsplit("/", 1)[-1] and path.rsplit(".", 1)[-1] in MEDIA_EXTENSIONS


# --------------------------------------------------------------------------- direct files

def fetch_direct(url: str, dest_dir: Path, max_bytes: int, on_progress: Callable[[float, Optional[str]], None],
                 is_cancelled: Callable[[], bool], allow_private: bool = False) -> Retrieved:
    current = url
    with httpx.Client(follow_redirects=False, timeout=httpx.Timeout(30.0, read=60.0),
                      headers={"User-Agent": USER_AGENT}) as client:
        for _ in range(6):
            check_url(current, allow_private)
            with client.stream("GET", current) as resp:
                # Check the address we actually connected to: DNS may have
                # answered differently than during check_url (DNS rebinding).
                if not allow_private:
                    stream = resp.extensions.get("network_stream")
                    peer = stream.get_extra_info("server_addr") if stream else None
                    if not peer or not _is_public(ipaddress.ip_address(str(peer[0]).split("%")[0])):
                        raise RetrievalError("That link resolved to a local or private network address, "
                                             "which is blocked.")
                if resp.is_redirect:
                    current = urljoin(current, resp.headers.get("location", ""))
                    continue
                if resp.status_code >= 400:
                    raise RetrievalError(f"The server answered {resp.status_code} for that link")
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if not (ctype.startswith(("audio/", "video/")) or ctype in ("application/octet-stream", "application/ogg")
                        or looks_like_media_file(current)):
                    raise RetrievalError("That link is a web page, not a media file, and no supported site extractor "
                                         "matched it. Paste a direct link to an audio/video file or a supported site.")
                total = int(resp.headers.get("content-length") or 0)
                if total and total > max_bytes:
                    raise RetrievalError(f"That file is larger than the {max_bytes // 2**20} MB limit")
                name = Path(urlparse(current).path).name or "download"
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else "bin"
                ext = ext if ext in MEDIA_EXTENSIONS else "bin"
                dest = dest_dir / f"source.{ext}"
                done = 0
                with open(dest, "wb") as fh:
                    for chunk in resp.iter_bytes(1 << 16):
                        if is_cancelled():
                            raise Cancelled()
                        done += len(chunk)
                        if done > max_bytes:
                            raise RetrievalError(f"That file is larger than the {max_bytes // 2**20} MB limit")
                        fh.write(chunk)
                        on_progress(done / total if total else 0.0, f"{done / 2**20:.1f} MB")
                stem = re.sub(r"[_]+", " ", name.rsplit(".", 1)[0]) if "." in name else name
                return Retrieved(path=dest, title=None, source="direct", webpage_url=url,
                                 extra={"fallback_title": _unquote(stem)})
    raise RetrievalError("Too many redirects")


def _unquote(s: str) -> str:
    from urllib.parse import unquote
    return unquote(s).strip() or "audio"


# --------------------------------------------------------------------------- yt-dlp

def ytdlp_version() -> Optional[str]:
    try:
        from yt_dlp.version import __version__
        return __version__
    except Exception:
        return None


def _friendly_ytdlp_error(msg: str) -> str:
    m = msg.lower()
    if "drm" in m:
        return "This media is DRM-protected. CueReady does not circumvent copy protection."
    if "unsupported url" in m or "no suitable extractor" in m:
        return "This site isn't supported. Paste a direct link to an audio/video file, or upload the file."
    if "sign in to confirm" in m or "not a bot" in m:
        return ("YouTube asked for a bot check. Update yt-dlp (run ./start.sh --update on the Mac)"
                " and make sure Deno is installed; if it persists, try again later from your home network.")
    if "private video" in m or "members-only" in m or "join this channel" in m:
        return "This video is private or members-only, so it can't be retrieved."
    if "age" in m and "restricted" in m:
        return "This video is age-restricted and needs a signed-in account; CueReady does not use accounts."
    if "video unavailable" in m or "removed" in m:
        return "This video is unavailable."
    if "larger than max-filesize" in m or "file is larger" in m:
        return "That media is larger than the size limit."
    if "javascript" in m or "js runtime" in m or "deno" in m:
        return "yt-dlp needs a JavaScript runtime for YouTube. On macOS: brew install deno"
    return "Couldn't retrieve that link: " + msg.split("ERROR:")[-1].strip()[:240]


class _QuietLogger:
    """yt-dlp reports errors through exceptions; keep the terminal clean."""
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def fetch_with_ytdlp(url: str, dest_dir: Path, max_bytes: int, max_duration: int,
                     on_progress: Callable[[float, Optional[str]], None], is_cancelled: Callable[[], bool],
                     on_metadata: Callable[[dict], None] | None = None) -> Retrieved:
    try:
        import yt_dlp
    except ImportError:
        raise RetrievalError("Link retrieval needs yt-dlp. Install it with: pip install 'yt-dlp[default]'") from None

    def hook(d: dict) -> None:
        if is_cancelled():
            raise Cancelled()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            speed = d.get("speed")
            detail = f"{done / 2**20:.1f} MB" + (f" · {speed / 2**20:.1f} MB/s" if speed else "")
            on_progress(done / total if total else 0.0, detail)

    opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "outtmpl": {"default": str(dest_dir / "source.%(ext)s")},
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "max_filesize": max_bytes,
        "socket_timeout": 30,
        "allowed_extractors": ["default", "-generic"],
        "overwrites": True,
        "cachedir": False,
        "postprocessors": [],
        "logger": _QuietLogger(),
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info is None:
                raise RetrievalError("Nothing could be retrieved from that link")
            if info.get("_type") == "playlist":
                raise RetrievalError("That's a playlist. Paste the individual video links (one per line) instead.")
            if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
                raise RetrievalError("Live streams can't be converted. Try again once it has finished.")
            duration = info.get("duration")
            if duration and duration > max_duration:
                raise RetrievalError(f"That media is {duration / 60:.0f} min long; the limit is {max_duration // 60} min.")
            meta = {
                "title": info.get("track") or info.get("title"),
                "artist": info.get("artist") or info.get("creator") or info.get("uploader") or info.get("channel"),
                "thumbnail": info.get("thumbnail"),
                "duration": duration,
                "webpage_url": info.get("webpage_url") or url,
                "extractor": info.get("extractor_key"),
                "license": info.get("license"),
            }
            if on_metadata:
                on_metadata(meta)
            ydl.process_ie_result(info, download=True)
    except Cancelled:
        raise
    except RetrievalError:
        raise
    except Exception as exc:  # yt_dlp.utils.DownloadError and friends
        if isinstance(exc.__cause__, Cancelled) or "Cancelled" in type(exc).__name__:
            raise Cancelled() from None
        raise RetrievalError(_friendly_ytdlp_error(str(exc))) from None

    files = [p for p in dest_dir.glob("source.*") if not p.name.endswith((".part", ".ytdl"))]
    if not files:
        raise RetrievalError("The download finished but no media file was produced")
    return Retrieved(path=files[0], title=meta["title"], artist=meta["artist"], thumbnail=meta["thumbnail"],
                     duration=duration, source=meta["extractor"] or "yt-dlp", webpage_url=meta["webpage_url"],
                     extra={"license": meta["license"]})


def spotify_metadata(url: str) -> dict:
    """Title/artwork for a Spotify link via its public oEmbed endpoint (metadata only, no audio)."""
    try:
        r = httpx.get("https://open.spotify.com/oembed", params={"url": url}, timeout=8,
                      headers={"User-Agent": USER_AGENT})
        if r.status_code == 200:
            d = r.json()
            return {"title": d.get("title"), "thumbnail": d.get("thumbnail_url")}
    except Exception:
        pass
    return {}
