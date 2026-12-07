"""In-memory job table, worker pool and output naming.

The server is a single local process, so a dict plus a small thread pool is all
the bookkeeping this needs — no database.
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import config, converter, downloader, extractor

ACTIVE_STATUSES = {"queued", "working", "converting"}
MAX_JOBS = 60

_WINDOWS_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def safe_stem(title: str | None, fallback: str = "instagram-video") -> str:
    base = re.sub(r"[^\w\s.\-]", "", title or "", flags=re.UNICODE)
    base = re.sub(r"\s+", " ", base).strip(" .-_")
    base = base[:80].strip(" .-_")
    if not base:
        base = fallback
    if base.split(".")[0].lower() in _WINDOWS_RESERVED:
        base = f"{fallback}-{base}"
    return base


def unique_path(directory: Path, stem: str, suffix: str = ".mp4") -> Path:
    candidate = directory / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{stem} ({counter}){suffix}"
        counter += 1
    return candidate


class Job:
    def __init__(self, url: str, job_id: str | None = None, format: str = "mp4") -> None:
        self.id = job_id or uuid.uuid4().hex[:12]
        self.url = url
        self.platform = extractor.platform_of(url)
        self.format = "mp3" if format == "mp3" else "mp4"
        self._archived = False
        self.status = "queued"
        self.stage = "Queued"
        self.progress = 0.0
        self.title: str | None = None
        self.uploader: str | None = None
        self.thumbnail: str | None = None
        self.duration: float | None = None
        self.error: str | None = None
        self.hint: str | None = None
        self.files: list[dict[str, Any]] = []
        self.created_at = time.time()
        self.cancel_event = threading.Event()
        self.downloaded_bytes = 0
        self.total_bytes = 0
        self.speed = 0.0
        self.eta: float | None = None
        self._last_bytes = 0
        self._last_time = time.time()

    def set_transfer(self, done: int, total: int) -> None:
        now = time.time()
        elapsed = now - self._last_time
        delta = done - self._last_bytes
        if elapsed > 0 and delta >= 0:
            instant = delta / elapsed
            # Smooth the speed a little so the UI doesn't jitter.
            self.speed = instant if self.speed == 0 else (self.speed * 0.6 + instant * 0.4)
        self._last_bytes = done
        self._last_time = now
        self.downloaded_bytes = int(done or 0)
        self.total_bytes = int(total or 0)
        if self.speed and self.total_bytes > self.downloaded_bytes:
            self.eta = (self.total_bytes - self.downloaded_bytes) / self.speed
        else:
            self.eta = None

    # -- worker thread side -------------------------------------------------
    def set_meta(self, **values: Any) -> None:
        for key, value in values.items():
            if value and not getattr(self, key, None):
                setattr(self, key, value)

    def set_progress(self, stage: str, progress: float) -> None:
        self.stage = stage
        self.progress = max(0.0, min(1.0, progress))

    def run(self, settings: dict[str, Any]) -> None:
        workdir = config.CACHE_DIR / self.id
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            self.status = "working"
            self.stage = "Contacting YouTube" if self.platform == "youtube" else "Contacting Instagram"
            result = downloader.run(self, settings, workdir)
            if self.cancel_event.is_set():
                raise downloader.DownloadCancelled()

            self.set_meta(
                title=result.get("title"),
                uploader=result.get("uploader"),
                thumbnail=result.get("thumbnail"),
                duration=result.get("duration"),
            )

            sources: list[Path] = result["files"]
            total = len(sources)
            fallback = f"{self.platform}-{'audio' if self.format == 'mp3' else 'video'}"
            stem = safe_stem(result.get("title"), fallback=fallback)
            suffix = ".mp3" if self.format == "mp3" else ".mp4"
            verb = "Extracting MP3" if self.format == "mp3" else "Converting to MP4"
            produced: list[dict[str, Any]] = []

            self.status = "converting"
            for index, source in enumerate(sources):
                if self.cancel_event.is_set():
                    raise downloader.DownloadCancelled()
                if total > 1:
                    name_stem = f"{stem} {index + 1}"
                    self.set_progress(f"Converting {index + 1}/{total}", 0.85 + 0.15 * index / total)
                else:
                    name_stem = stem
                    self.set_progress(verb, 0.85)

                target = unique_path(config.DOWNLOADS_DIR, name_stem, suffix)

                def _progress(fraction: float, _index: int = index, _total: int = total) -> None:
                    self.set_progress(
                        f"Converting {_index + 1}/{_total}" if _total > 1 else verb,
                        0.85 + 0.15 * ((_index + fraction) / _total),
                    )

                if self.format == "mp3":
                    converted = converter.to_mp3(source, target, on_progress=_progress)
                else:
                    converted = converter.to_mp4(source, target, on_progress=_progress)
                # The source site doesn't always report a duration; the converter just measured one.
                self.set_meta(duration=converted.get("duration") or None)
                produced.append(
                    {
                        "index": len(produced),
                        "name": target.name,
                        "path": str(target),
                        "size": converted["size"],
                        "mode": converted["mode"],
                        "width": converted["width"],
                        "height": converted["height"],
                    }
                )

            if not produced:
                raise converter.ConversionError("No video found in this post.")

            self.files = produced
            self.status = "ready"
            self.stage = "Ready"
            self.progress = 1.0
        except downloader.DownloadCancelled:
            self.status = "cancelled"
            self.stage = "Stopped"
            self.progress = 0.0
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI verbatim
            message = str(exc).strip() or exc.__class__.__name__
            self.error = message[:600]
            self.hint = downloader.friendly_error(message, self.platform)
            self.status = "error"
            self.stage = "Failed"
            self.progress = 0.0
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    # -- HTTP side ----------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "url": self.url,
            "platform": self.platform,
            "format": self.format,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 4),
            "percent": round(self.progress * 100),
            "speed": round(self.speed, 1),
            "eta": round(self.eta, 1) if self.eta is not None else None,
            "downloaded": self.downloaded_bytes,
            "total": self.total_bytes,
            "title": self.title,
            "uploader": self.uploader,
            "thumbnail": self.thumbnail,
            "duration": self.duration,
            "error": self.error,
            "hint": self.hint,
            "files": [
                {
                    "index": item["index"],
                    "name": item["name"],
                    "size": item["size"],
                    "mode": item["mode"],
                    "width": item["width"],
                    "height": item["height"],
                }
                for item in self.files
            ],
            "created_at": self.created_at,
            "archived": bool(getattr(self, "_archived", False)),
        }

    def file_at(self, index: int) -> dict[str, Any] | None:
        for item in self.files:
            if item["index"] == index:
                return item
        return None


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._lock = threading.Lock()
        workers = min(8, max(2, (os.cpu_count() or 2)))
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="reel")
        # Restore previously persisted (finished) jobs so restarts don't wipe history.
        try:
            from . import storage

            for record in storage.load_jobs():
                job = storage.record_to_job(record)
                self._jobs[job.id] = job
                self._order.append(job.id)
        except Exception:  # noqa: BLE001 - persistence is best-effort
            pass

    def create(self, url: str, format: str = "mp4") -> Job:
        job = Job(url, format=format)
        with self._lock:
            self._jobs[job.id] = job
            self._order.append(job.id)
            self._prune()
        settings = config.load_settings()
        self._pool.submit(self._run, job, settings)
        return job

    def _run(self, job: Job, settings: dict[str, Any]) -> None:
        try:
            job.run(settings)
        except Exception:  # noqa: BLE001 - job.run already records failures
            job.status = "error"
            job.stage = "Failed"
        finally:
            # Persist finished jobs so they survive a restart.
            if not getattr(job, "_archived", False):
                try:
                    from . import storage

                    storage.save_job(storage.job_to_record(job))
                except Exception:  # noqa: BLE001 - persistence is best-effort
                    pass

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        with self._lock:
            jobs = [self._jobs[job_id] for job_id in self._order if job_id in self._jobs]
        return list(reversed(jobs))

    def cancel(self, job_id: str) -> Job | None:
        job = self.get(job_id)
        if not job:
            return None
        job.cancel_event.set()
        if job.status in ACTIVE_STATUSES:
            job.status = "cancelled"
            job.stage = "Stopped"
            job.progress = 0.0
        return job

    def delete(self, job_id: str) -> bool:
        job = self.get(job_id)
        if not job:
            return False
        job.cancel_event.set()
        for item in job.files:
            try:
                Path(item["path"]).unlink(missing_ok=True)
            except OSError:
                pass
        with self._lock:
            self._jobs.pop(job_id, None)
            if job_id in self._order:
                self._order.remove(job_id)
        try:
            from . import storage

            storage.delete_job(job_id)
        except Exception:  # noqa: BLE001 - persistence is best-effort
            pass
        return True

    def _prune(self) -> None:
        """Drop the oldest finished jobs so a long session can't grow forever."""
        while len(self._order) > MAX_JOBS:
            for job_id in self._order:
                if self._jobs.get(job_id) and self._jobs[job_id].status not in ACTIVE_STATUSES:
                    self._jobs.pop(job_id, None)
                    self._order.remove(job_id)
                    try:
                        from . import storage

                        storage.delete_job(job_id)
                    except Exception:  # noqa: BLE001
                        pass
                    break
            else:
                return  # everything is still running


manager = JobManager()
