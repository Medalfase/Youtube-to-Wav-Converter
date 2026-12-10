"""HTTP API and static web app."""
from __future__ import annotations

import hmac
import os
import secrets
import threading
from contextlib import asynccontextmanager
import json
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, audio, retrieval
from .config import Settings
from .filenames import ascii_fallback
from .jobs import JobManager
from .presets import OptionsError, public_catalog, validate

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
COOKIE = "cueready_token"
LOOPBACK_NAMES = {"localhost", "127.0.0.1", "[::1]", "::1"}
PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip", "tailscale-user-login", "x-forwarded-host")
MAX_PARALLEL_UPLOADS = 4


def load_or_create_token(data_dir: Path) -> str:
    """A long random token kept across restarts, so a phone's saved login keeps working."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "access-token"
    try:
        token = path.read_text().strip()
        if len(token) >= 24:
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(24)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(token)
    return token

PREVIEWABLE = {"wav": "audio/wav", "mp3": "audio/mpeg", "flac": "audio/flac", "m4a": "audio/mp4",
               "aiff": "audio/aiff", "opus": "audio/ogg", "ogg": "audio/ogg"}

CSP = ("default-src 'self'; img-src 'self' data: blob: https:; media-src 'self' blob:; "
       "style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


def _local_names() -> set[str]:
    names = {"localhost", "127.0.0.1", "::1", "[::1]"}
    try:
        host = socket.gethostname()
        names |= {host.lower(), f"{host.split('.')[0].lower()}.local"}
        for info in socket.getaddrinfo(host, None):
            names.add(info[4][0])
    except OSError:
        pass
    try:  # the address used for the default route = the LAN address
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))
        names.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return names


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()
    if not settings.token:
        settings.token = load_or_create_token(Path(settings.data_dir))
    manager = JobManager(settings)
    preview_locks: dict[str, threading.Lock] = {}
    preview_guard = threading.Lock()
    uploads_in_flight = [0]
    @asynccontextmanager
    async def lifespan(_app):
        yield
        manager.shutdown()

    app = FastAPI(title="CueReady", version=__version__, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.settings = settings
    app.state.manager = manager
    allowed_hosts = {h.lower() for h in settings.allowed_hosts} | _local_names()

    def bare_host(host: str) -> str:
        host = host.lower().strip()
        if host.startswith("["):
            return host.split("]")[0] + "]"
        return host.rsplit(":", 1)[0] if host.count(":") == 1 else host

    def host_ok(host: str) -> bool:
        h = bare_host(host)
        return h in allowed_hosts or h.endswith(".ts.net")

    def is_local_browser(request: Request) -> bool:
        """This Mac's own browser talking straight to the server: no token needed.
        Anything proxied (Tailscale Serve, a reverse proxy) or addressed by another
        name must present the token, even though it arrives from 127.0.0.1."""
        client = request.client.host if request.client else ""
        if client not in ("127.0.0.1", "::1"):
            return False
        if bare_host(request.headers.get("host", "")) not in LOOPBACK_NAMES:
            return False
        return not any(h in request.headers for h in PROXY_HEADERS)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # DNS-rebinding protection: only answer to names we know.
        if not host_ok(request.headers.get("host", "")):
            return JSONResponse({"error": "Unknown host"}, status_code=421)
        # Cross-site protection for anything that changes state.
        # The Origin must be this very site, not merely another allowed name.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc.lower() != request.headers.get("host", "").lower():
                return JSONResponse({"error": "Cross-site request refused"}, status_code=403)
        path = request.url.path
        if not is_local_browser(request):
            supplied = request.query_params.get("token")
            if supplied and path == "/" and hmac.compare_digest(supplied, settings.token):
                resp = RedirectResponse("/", status_code=303)
                resp.set_cookie(COOKIE, settings.token, httponly=True, samesite="strict", max_age=60 * 60 * 24 * 90,
                                secure=request.url.scheme == "https")
                return resp
            if path.startswith("/api/") and path != "/api/ping":
                bearer = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
                given = bearer or request.cookies.get(COOKIE, "")
                if not given or not hmac.compare_digest(given, settings.token):
                    return JSONResponse({"error": "Access token required. Open the link shown in the CueReady "
                                                  "terminal window on your Mac."}, status_code=401)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # ------------------------------------------------------------------ info
    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    @app.get("/api/health")
    def health():
        return {
            "version": __version__,
            "ffmpeg": audio.ffmpeg_info(),
            "yt_dlp": retrieval.ytdlp_version(),
            "js_runtime": next((r for r in ("deno", "node", "qjs") if shutil.which(r)), None),
            "lan": settings.lan,
            "limits": {"max_upload_mb": settings.max_upload_bytes // 2**20,
                       "max_duration_min": settings.max_duration_seconds // 60,
                       "ttl_hours": settings.ttl_seconds / 3600},
        }

    @app.get("/api/presets")
    def presets():
        return public_catalog()

    # ------------------------------------------------------------------ jobs
    def _options(body: dict) -> tuple:
        raw = dict(body.get("options") or {})
        preset = body.get("preset")
        if preset:
            raw["preset"] = preset
        try:
            return validate(raw), preset
        except OptionsError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/jobs/url")
    async def create_url_jobs(request: Request):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(400, "Expected JSON") from None
        urls = body.get("urls") or ([body["url"]] if body.get("url") else [])
        urls = [u.strip() for u in urls if isinstance(u, str) and u.strip()][:25]
        if not urls:
            raise HTTPException(422, "Paste at least one link")
        if body.get("authorized") is not True:
            raise HTTPException(422, "Confirm that you own this media or have permission to download it.")
        opts, preset = _options(body)
        checked = []
        for u in urls:
            service = retrieval.drm_service(u)
            if service:
                meta = retrieval.spotify_metadata(u) if service == "Spotify" else {}
                raise HTTPException(422, {
                    "message": f"{service} streams are DRM-protected, and CueReady does not circumvent copy "
                               "protection. If you own a copy of this track, upload the file instead.",
                    "service": service, "metadata": meta,
                })
            try:
                checked.append(retrieval.check_url(u, settings.allow_private_urls))
            except retrieval.RetrievalError as exc:
                raise HTTPException(422, f"{u[:80]}: {exc}") from None
        jobs = [manager.submit_url(u, opts, preset) for u in checked]
        return {"jobs": [j.public() for j in jobs]}

    @app.post("/api/jobs/upload")
    async def upload(request: Request, filename: str = "upload", preset: Optional[str] = None,
                     options: Optional[str] = None):
        try:
            raw_opts = json.loads(options) if options else {}
            if not isinstance(raw_opts, dict):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "options must be a JSON object") from None
        opts, preset = _options({"options": raw_opts, "preset": preset})
        declared = int(request.headers.get("content-length") or 0)
        if declared > settings.max_upload_bytes:
            raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 2**20} MB limit")
        free = shutil.disk_usage(manager.root).free
        if free < max(declared, 1) * 3 + 512 * 2**20:   # source + output + preview, plus a margin
            raise HTTPException(507, "Not enough free disk space on the Mac for this file")
        if uploads_in_flight[0] >= MAX_PARALLEL_UPLOADS:
            raise HTTPException(429, "Too many uploads at once; wait for one to finish")
        uploads_in_flight[0] += 1
        try:
            return await _receive_upload(request, filename, opts, preset)
        finally:
            uploads_in_flight[0] -= 1

    async def _receive_upload(request: Request, filename: str, opts, preset):
        job = manager.new_upload(filename, opts, preset)
        received = 0
        try:
            with open(job.source_path, "wb") as fh:
                async for chunk in request.stream():
                    received += len(chunk)
                    if received > settings.max_upload_bytes:
                        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 2**20} MB limit")
                    fh.write(chunk)
        except BaseException:
            manager.delete(job)
            raise
        if received == 0:
            manager.delete(job)
            raise HTTPException(422, "The uploaded file is empty")
        manager.start(job)
        return {"jobs": [job.public()]}

    def _job(job_id: str):
        job = manager.get(job_id)
        if not job:
            raise HTTPException(404, "This conversion no longer exists (finished files are removed after "
                                     f"{settings.ttl_seconds // 3600} hours).")
        return job

    @app.get("/api/jobs")
    def list_jobs():
        return {"jobs": [j.public() for j in manager.list()]}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        return _job(job_id).public()

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str):
        job = _job(job_id)
        manager.cancel(job)
        return job.public()

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str):
        manager.delete(_job(job_id))
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/reconvert")
    async def reconvert(job_id: str, request: Request):
        old = _job(job_id)
        try:
            body = await request.json()
        except Exception:
            body = {}
        opts, preset = _options(body)
        try:
            job = manager.reconvert(old, opts, preset)
        except FileNotFoundError as exc:
            raise HTTPException(410, str(exc)) from None
        return {"jobs": [job.public()]}

    def _output(job) -> Path:
        if job.status != "done" or not job.output_file:
            raise HTTPException(409, "The file isn't ready yet")
        path = job.dir / job.output_file
        if not path.exists():
            raise HTTPException(410, "The file has been cleaned up")
        return path

    @app.get("/api/jobs/{job_id}/download")
    def download(job_id: str):
        job = _job(job_id)
        path = _output(job)
        name = job.download_name or path.name
        disposition = f"attachment; filename=\"{ascii_fallback(name)}\"; filename*=UTF-8''{quote(name)}"
        return FileResponse(path, media_type="application/octet-stream", headers={"Content-Disposition": disposition})

    @app.get("/api/jobs/{job_id}/audio")
    def play(job_id: str):
        job = _job(job_id)
        path = _output(job)
        return FileResponse(path, media_type=PREVIEWABLE.get(path.suffix.lstrip("."), "application/octet-stream"))

    @app.get("/api/jobs/{job_id}/preview")
    def preview(job_id: str):
        job = _job(job_id)
        src = _output(job)
        dest = job.dir / "preview.m4a"
        with preview_guard:
            lock = preview_locks.setdefault(job.id, threading.Lock())
        with lock:  # one encoder per job; others wait, then reuse the finished file
            if not dest.exists():
                tmp = job.dir / "preview.partial.m4a"
                try:
                    audio.make_preview(src, tmp)
                    os.replace(tmp, dest)
                except (subprocess.SubprocessError, OSError):
                    tmp.unlink(missing_ok=True)
                    raise HTTPException(500, "Couldn't build a preview") from None
        return FileResponse(dest, media_type="audio/mp4")

    @app.get("/api/jobs/{job_id}/artwork")
    def artwork(job_id: str):
        job = _job(job_id)
        path = job.dir / "artwork.jpg"
        if not path.exists():
            raise HTTPException(404, "No artwork")
        return FileResponse(path, media_type="image/jpeg")

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        detail = exc.detail
        body = detail if isinstance(detail, dict) else {"message": str(detail)}
        body.setdefault("message", "Error")
        return JSONResponse({"error": body["message"], **{k: v for k, v in body.items() if k != "message"}},
                            status_code=exc.status_code)

    # ------------------------------------------------------------------ web app
    @app.get("/sw.js")
    def service_worker():
        return FileResponse(WEB_DIR / "sw.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    return app
