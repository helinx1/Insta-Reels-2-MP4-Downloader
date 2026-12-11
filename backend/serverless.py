"""One-request download API for stateless hosts such as Vercel.

The desktop app keeps a job queue in memory and serves finished files from a
local folder. A serverless host has neither: every request may land on a fresh
instance, so this variant does the whole download and conversion inside the
request and streams the MP4 straight back.
"""

from __future__ import annotations

import functools
import io
import os
import shutil
import time
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, downloader, extractor, kvstore, ratelimit
from .jobs import Job

# scripts/fetch_ffmpeg.py bundles the binaries at build time; the deployment
# itself is read-only, so a copy that needs the executable bit goes here.
FFMPEG_DIR = Path("/tmp/reel-to-mp4/bin")
FILE_TTL_SECONDS = 30 * 60

config.ensure_dirs()

app = FastAPI(title="Reel to MP4", version="1.0.0", docs_url=None, redoc_url=None)

# This endpoint downloads and converts inside the request, so it is the costly
# route and is throttled per client even when no environment variable is set.
DIRECT_RATE_LIMIT_DEFAULT = 10
_limiter = ratelimit.SlidingWindow(ratelimit.limit_from_env(DIRECT_RATE_LIMIT_DEFAULT))


def _rate_limited(request: Request) -> bool:
    peer = request.client.host if request.client else None
    return not _limiter.allow(ratelimit.client_key(request.headers, peer))


class UrlIn(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    format: Literal["mp4", "mp3"] = "mp4"


def _ensure_executable(configured: str) -> str | None:
    """Return a runnable path, fixing the mode bit or copying into the temp dir."""
    if not configured:
        return None
    path = Path(configured)
    if not path.is_file():
        return None
    if os.access(path, os.X_OK):
        return str(path)
    try:
        path.chmod(0o755)
        return str(path)
    except OSError:
        target = FFMPEG_DIR / path.name
        try:
            FFMPEG_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            target.chmod(0o755)
        except OSError:
            return None
        return str(target)


@functools.lru_cache(maxsize=1)
def _tools_ready() -> bool:
    """Use the bundled binary, falling back to whatever the host has on PATH."""
    bundled = _ensure_executable(os.environ.get("FFMPEG_PATH", ""))
    if bundled:
        os.environ["FFMPEG_PATH"] = bundled
        return True
    return config.ffmpeg_path() is not None


def _clean_old_files() -> None:
    """The temp filesystem is small and shared by every request on this instance."""
    cutoff = time.time() - FILE_TTL_SECONDS
    for path in config.DOWNLOADS_DIR.glob("*"):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue


@app.get("/api/health")
def health() -> dict:
    ready = _tools_ready()
    report = config.tool_report()
    return {
        "ok": bool(ready and report["ready"]),
        "mode": "direct",
        "platforms": ["instagram", "youtube"],
        "formats": ["mp4", "mp3"],
        "tools": report,
    }


@app.get("/api/history")
def list_history(platform: str | None = None, q: str | None = None) -> dict:
    try:
        rows = kvstore.load_history(
            platform=platform if platform in ("instagram", "youtube") else None,
            q=q,
        )
    except kvstore.KVError:
        rows = []
    return {"count": len(rows), "history": rows}


@app.delete("/api/history/{job_id}")
def delete_history_row(job_id: str) -> dict:
    try:
        removed = kvstore.delete_history(job_id)
    except kvstore.KVError:
        raise HTTPException(status_code=503, detail="History is unavailable.") from None
    if removed == 0:
        raise HTTPException(status_code=404, detail="That download isn't in the history.")
    return {"deleted": job_id}


@app.post("/api/preview")
def preview_url(body: UrlIn) -> dict:
    try:
        url = extractor.normalize_url(body.url)
    except extractor.InvalidUrl as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        return downloader.preview(url, config.load_settings())
    except downloader.DownloadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/download")
def download(body: UrlIn, request: Request) -> Response:
    if _rate_limited(request):
        raise HTTPException(
            status_code=429,
            detail="Too many downloads from this address. Wait a minute and try again.",
            headers={"Retry-After": "60"},
        )

    try:
        url = extractor.normalize_url(body.url)
    except extractor.InvalidUrl as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not _tools_ready():
        raise HTTPException(
            status_code=503,
            detail="This deployment has no ffmpeg build, so it cannot convert the video.",
        )

    _clean_old_files()
    job = Job(url, format=body.format)
    job.run(config.load_settings())

    if job.status != "ready" or not job.files:
        detail = job.error or "The download failed for an unknown reason."
        if job.hint:
            detail = f"{detail} {job.hint}"
        raise HTTPException(status_code=502, detail=detail)

    # Record the finished download in KV (stateless history); a KV outage
    # must never fail the download.
    try:
        kvstore.save_history(job.to_dict())
    except kvstore.KVError:
        pass

    files = [Path(item["path"]) for item in job.files]
    if len(files) == 1 and files[0].is_file():
        media_type = "audio/mpeg" if files[0].suffix.lower() == ".mp3" else "video/mp4"
        return FileResponse(
            files[0],
            media_type=media_type,
            filename=str(job.files[0]["name"]),
        )

    # Carousel posts produce several clips; hand them back as one archive.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_STORED) as bundle:
        for item, path in zip(job.files, files, strict=False):
            if path.is_file():
                bundle.write(path, arcname=str(item["name"]))
    archive_name = Path(str(job.files[0]["name"])).stem + ".zip"
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{archive_name}"'},
    )


# Registered last so the API routes above win over the static handler.
app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="frontend")
