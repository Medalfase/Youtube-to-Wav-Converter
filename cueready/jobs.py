"""In-memory job queue: retrieve -> probe -> convert -> verify, with cleanup."""
from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import audio, retrieval
from .config import Settings
from .filenames import build_filename
from .presets import ConvertOptions

ACTIVE = {"queued", "downloading", "analyzing", "converting"}


@dataclass
class Job:
    id: str
    kind: str                         # "url" | "upload" | "reconvert"
    options: ConvertOptions
    preset: Optional[str]
    dir: Path
    source_url: Optional[str] = None
    original_name: Optional[str] = None
    status: str = "queued"
    progress: float = 0.0             # 0..1 overall
    stage_detail: Optional[str] = None
    error: Optional[str] = None
    title: Optional[str] = None
    artist: Optional[str] = None
    thumbnail: Optional[str] = None
    has_artwork: bool = False
    duration: Optional[float] = None
    source_info: Optional[dict] = None
    output_info: Optional[dict] = None
    output_file: Optional[str] = None  # internal name inside dir
    download_name: Optional[str] = None
    notes: list = field(default_factory=list)
    created: float = field(default_factory=time.time)
    finished: Optional[float] = None
    cancelled: bool = False
    source_path: Optional[Path] = None
    _proc: object = None

    def public(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "status": self.status, "progress": round(self.progress, 4),
            "detail": self.stage_detail, "error": self.error, "title": self.title, "artist": self.artist,
            "thumbnail": self.thumbnail, "artwork_url": f"/api/jobs/{self.id}/artwork" if self.has_artwork else None,
            "duration": self.duration, "source": self.source_info, "output": self.output_info,
            "filename": self.download_name, "notes": self.notes, "preset": self.preset,
            "options": self.options.to_dict(), "source_url": self.source_url, "original_name": self.original_name,
            "created": self.created, "finished": self.finished,
            "download_url": f"/api/jobs/{self.id}/download" if self.status == "done" else None,
            "can_reconvert": bool(self.source_path and self.source_path.exists()),
        }


class JobManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = Path(settings.data_dir) / "jobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=settings.workers, thread_name_prefix="cueready")
        self._stop = threading.Event()
        self._purge_orphans()
        self._janitor = threading.Thread(target=self._cleanup_loop, daemon=True, name="cueready-cleanup")
        self._janitor.start()

    # ------------------------------------------------------------------ creation
    def _new(self, kind: str, options: ConvertOptions, preset: Optional[str], **kw) -> Job:
        job_id = uuid.uuid4().hex
        d = self.root / job_id
        d.mkdir(parents=True)
        job = Job(id=job_id, kind=kind, options=options, preset=preset, dir=d, **kw)
        with self.lock:
            self.jobs[job_id] = job
        return job

    def submit_url(self, url: str, options: ConvertOptions, preset: Optional[str]) -> Job:
        job = self._new("url", options, preset, source_url=url)
        self.pool.submit(self._run, job)
        return job

    def new_upload(self, filename: str, options: ConvertOptions, preset: Optional[str]) -> Job:
        """Create the job; the caller streams the upload to job.source_path, then calls start()."""
        safe_ext = Path(filename).suffix.lower()[:8].lstrip(".")
        safe_ext = "".join(c for c in safe_ext if c.isalnum()) or "bin"
        job = self._new("upload", options, preset, original_name=Path(filename).name[:200])
        job.source_path = job.dir / f"source.{safe_ext}"
        return job

    def start(self, job: Job) -> None:
        self.pool.submit(self._run, job)

    def reconvert(self, old: Job, options: ConvertOptions, preset: Optional[str]) -> Job:
        if not old.source_path or not old.source_path.exists():
            raise FileNotFoundError("The original source has been cleaned up; convert it again from the start.")
        job = self._new("reconvert", options, preset, source_url=old.source_url, original_name=old.original_name)
        job.source_path = job.dir / old.source_path.name
        try:
            os.link(old.source_path, job.source_path)
        except OSError:
            shutil.copy2(old.source_path, job.source_path)
        job.title, job.artist, job.thumbnail = old.title, old.artist, old.thumbnail
        if old.has_artwork and (old.dir / "artwork.jpg").exists():
            shutil.copy2(old.dir / "artwork.jpg", job.dir / "artwork.jpg")
            job.has_artwork = True
        self.pool.submit(self._run, job)
        return job

    # ------------------------------------------------------------------ queries
    def get(self, job_id: str) -> Optional[Job]:
        if not (len(job_id) == 32 and all(c in "0123456789abcdef" for c in job_id)):
            return None
        with self.lock:
            return self.jobs.get(job_id)

    def list(self) -> list[Job]:
        with self.lock:
            return sorted(self.jobs.values(), key=lambda j: j.created, reverse=True)

    def cancel(self, job: Job) -> None:
        job.cancelled = True
        proc = job._proc
        if proc is not None and getattr(proc, "poll", lambda: 0)() is None:
            proc.kill()

    def delete(self, job: Job) -> None:
        self.cancel(job)
        with self.lock:
            self.jobs.pop(job.id, None)
        shutil.rmtree(job.dir, ignore_errors=True)

    # ------------------------------------------------------------------ pipeline
    def _run(self, job: Job) -> None:
        s = self.settings
        if job.cancelled:
            return self._finish(job, "cancelled")
        try:
            fetch_weight = 0.5 if job.kind == "url" else 0.0
            meta: dict = {}
            fallback_title: Optional[str] = None
            if job.kind == "url":
                job.status = "downloading"

                def on_dl(frac: float, detail: Optional[str]) -> None:
                    job.progress = max(job.progress, frac * fetch_weight)
                    job.stage_detail = detail

                def on_meta(m: dict) -> None:
                    meta.update(m)
                    job.title, job.artist, job.thumbnail = m.get("title"), m.get("artist"), m.get("thumbnail")
                    job.duration = m.get("duration")

                url = job.source_url or ""
                if retrieval.looks_like_media_file(url) or s.direct_only:
                    got = retrieval.fetch_direct(url, job.dir, s.max_upload_bytes, on_dl, lambda: job.cancelled,
                                                 s.allow_private_urls)
                else:
                    try:
                        got = retrieval.fetch_with_ytdlp(url, job.dir, s.max_upload_bytes, s.max_duration_seconds,
                                                         on_dl, lambda: job.cancelled, on_meta)
                    except retrieval.RetrievalError as exc:
                        # Unknown site: it may still be a direct file without an extension.
                        if "isn't supported" not in str(exc):
                            raise
                        got = retrieval.fetch_direct(url, job.dir, s.max_upload_bytes, on_dl, lambda: job.cancelled,
                                                     s.allow_private_urls)
                job.source_path = got.path
                fallback_title = got.extra.get("fallback_title")
                job.title = job.title or got.title
                job.artist = job.artist or got.artist
                job.thumbnail = job.thumbnail or got.thumbnail
                if got.extra.get("license"):
                    job.notes.append(f"License stated by the source: {got.extra['license']}.")

            if job.cancelled:
                return self._finish(job, "cancelled")
            job.status, job.stage_detail = "analyzing", None
            assert job.source_path is not None
            info = audio.probe(job.source_path)
            if info.duration and info.duration > s.max_duration_seconds:
                raise audio.ProbeError(f"That media is {info.duration / 60:.0f} min long; the limit is "
                                       f"{s.max_duration_seconds // 60} min.")
            job.duration = info.duration or job.duration
            job.source_info = {**info.audio.to_dict(), "container": info.format_name, "had_video": info.has_video}
            if not job.title:
                job.title = (info.tags.get("title") or fallback_title
                             or (Path(job.original_name).stem if job.original_name else None))
            if not job.artist:
                job.artist = info.tags.get("artist") or info.tags.get("album_artist")
            if (info.has_cover or (info.has_video and not job.thumbnail)) and not job.has_artwork:
                job.has_artwork = audio.extract_cover(job.source_path, job.dir / "artwork.jpg",
                                                      seek=min(1.0, (info.duration or 0) / 2) if not info.has_cover else 0)
            if info.has_video:
                job.notes.append("Audio extracted from a video file; the picture was discarded.")

            peak = None
            if audio.needs_peak_check(info, job.options):
                job.stage_detail = "checking peak level"
                peak = audio.measure_peak_db(job.source_path)
                job.stage_detail = None
            if job.cancelled:
                return self._finish(job, "cancelled")
            job.status = "converting"
            plan = audio.plan_conversion(job.source_path, info, job.options, job.dir / "output",
                                         {"title": job.title, "artist": job.artist}, source_peak_db=peak)
            job.notes = job.notes + plan.notes

            def on_conv(frac: float) -> None:
                job.progress = max(job.progress, fetch_weight + frac * (1 - fetch_weight) * 0.98)

            audio.run_ffmpeg(plan.args, info.duration, on_conv, register=lambda p: setattr(job, "_proc", p))
            if job.cancelled:
                return self._finish(job, "cancelled")
            out = job.dir / f"output.{plan.extension}"
            job.output_info = audio.describe_output(out)   # independent check of what was written
            job.output_file = out.name
            job.download_name = build_filename(job.title, job.artist, plan.extension)
            job.progress = 1.0
            self._finish(job, "done")
        except retrieval.Cancelled:
            self._finish(job, "cancelled")
        except (retrieval.RetrievalError, audio.ProbeError, audio.ConvertError) as exc:
            if job.cancelled:
                return self._finish(job, "cancelled")
            self._finish(job, "error", str(exc))
        except Exception as exc:  # never leak a traceback to the UI
            self._finish(job, "error", f"Unexpected error: {type(exc).__name__}")
            import logging
            logging.getLogger("cueready").exception("job %s failed", job.id)

    def _finish(self, job: Job, status: str, error: Optional[str] = None) -> None:
        job.status, job.error, job.finished, job._proc = status, error, time.time(), None
        job.stage_detail = None
        if status == "cancelled":
            shutil.rmtree(job.dir, ignore_errors=True)
            job.source_path = None

    # ------------------------------------------------------------------ cleanup
    def _purge_orphans(self) -> None:
        """Remove job folders left over from a previous run (their jobs are gone)."""
        for d in self.root.iterdir():
            if d.is_dir() and len(d.name) == 32 and all(c in "0123456789abcdef" for c in d.name):
                shutil.rmtree(d, ignore_errors=True)

    def cleanup(self, now: Optional[float] = None) -> int:
        now = now or time.time()
        removed = 0
        for job in self.list():
            if job.status in ACTIVE:
                continue
            if now - (job.finished or job.created) > self.settings.ttl_seconds:
                self.delete(job)
                removed += 1
        return removed

    def _cleanup_loop(self) -> None:
        while not self._stop.wait(60):
            try:
                self.cleanup()
            except Exception:  # pragma: no cover
                pass

    def shutdown(self) -> None:
        self._stop.set()
        for job in self.list():
            self.cancel(job)
        self.pool.shutdown(wait=False, cancel_futures=True)
