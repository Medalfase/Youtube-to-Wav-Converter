"""Runtime settings, from command-line flags or CUEREADY_* environment variables."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


def default_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "CueReady"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "cueready"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("CUEREADY_DATA_DIR") or default_data_dir()))
    token: Optional[str] = field(default_factory=lambda: os.environ.get("CUEREADY_TOKEN") or None)
    allowed_hosts: list[str] = field(default_factory=lambda: [h for h in os.environ.get("CUEREADY_ALLOWED_HOSTS", "").split(",") if h])
    allow_private_urls: bool = field(default_factory=lambda: os.environ.get("CUEREADY_ALLOW_PRIVATE_URLS") == "1")
    direct_only: bool = False            # skip yt-dlp entirely (direct file links only)
    max_upload_bytes: int = field(default_factory=lambda: _env_int("CUEREADY_MAX_UPLOAD_MB", 4096) * 2**20)
    max_duration_seconds: int = field(default_factory=lambda: _env_int("CUEREADY_MAX_DURATION_MIN", 240) * 60)
    ttl_seconds: int = field(default_factory=lambda: _env_int("CUEREADY_TTL_HOURS", 6) * 3600)
    workers: int = field(default_factory=lambda: _env_int("CUEREADY_WORKERS", 2))

    @property
    def lan(self) -> bool:
        return self.host not in ("127.0.0.1", "localhost", "::1")
