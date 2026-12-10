"""Command line: `python -m cueready [--lan] [--port 8765]`."""
from __future__ import annotations

import argparse
import socket
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__
from .config import Settings


def _lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def _print_qr(url: str) -> None:
    try:
        import qrcode  # optional
    except ImportError:
        return
    qr = qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.print_ascii(invert=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cueready", description="CueReady audio converter")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--lan", action="store_true",
                   help="also listen on your local network (phone access); an access token is required")
    p.add_argument("--host", help="advanced: exact address to bind (default 127.0.0.1, or 0.0.0.0 with --lan)")
    p.add_argument("--token", help="access token (default: random when --lan is used)")
    p.add_argument("--data-dir", type=Path, help="where temporary files are kept")
    p.add_argument("--allow-private-urls", action="store_true",
                   help="allow links to local-network addresses (e.g. a NAS)")
    p.add_argument("--direct-only", action="store_true", help="disable yt-dlp; accept direct file links only")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--version", action="version", version=f"CueReady {__version__}")
    a = p.parse_args(argv)

    s = Settings()
    s.port = a.port
    s.host = a.host or ("0.0.0.0" if a.lan else "127.0.0.1")
    if a.data_dir:
        s.data_dir = a.data_dir
    if a.allow_private_urls:
        s.allow_private_urls = True
    s.direct_only = a.direct_only
    from .server import load_or_create_token
    s.token = a.token or s.token or load_or_create_token(Path(s.data_dir))

    try:
        from .audio import ffmpeg_path
        ffmpeg_path()
    except RuntimeError as exc:
        print(f"\n  {exc}\n", file=sys.stderr)
        return 1

    import uvicorn
    from .server import create_app

    app = create_app(s)
    local = f"http://127.0.0.1:{s.port}/"
    print(f"\n  CueReady {__version__}")
    print(f"  On this Mac:   {local}")
    print(f"  Phone / Tailscale: open https://<your-mac>.<tailnet>.ts.net/?token={s.token} once")
    if s.lan:
        lan = f"http://{_lan_ip()}:{s.port}/?token={s.token}"
        print(f"  On your phone: {lan}")
        print("  (Same Wi-Fi only. Plain HTTP: use Tailscale Serve for encrypted access and the installable app.)")
        _print_qr(lan)
    print(f"  Temporary files: {s.data_dir}  (auto-deleted after {s.ttl_seconds // 3600} h)")
    print("  Press Ctrl+C to stop.\n")
    if not a.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(local)).start()
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
