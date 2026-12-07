"""FastAPI app for the local Reel to MP4 downloader."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, downloader, extractor
from .jobs import manager

config.ensure_dirs()
config.cleanup_cache()

app = FastAPI(title="Reel to MP4", version="1.0.0", docs_url=None, redoc_url=None)

# --- Hardening for public exposure (optional, env-driven) -----------------
_API_KEY = os.environ.get("API_KEY", "").strip()
_RATE_LIMIT = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "0") or "0")
_rate_buckets: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def hardening_middleware(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    # Auth: only enforced when API_KEY is set (local dev stays open).
    if _API_KEY:
        supplied = request.headers.get("x-api-key", "")
        if supplied != _API_KEY:
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing or invalid API key."},
                headers={"WWW-Authenticate": "ApiKey"},
            )

    # Rate limit job creation per client IP.
    if _RATE_LIMIT > 0 and request.method == "POST" and path == "/api/jobs":
        client = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = _rate_buckets[client]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= _RATE_LIMIT:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Slow down and retry in a minute."},
            )
        bucket.append(now)

    return await call_next(request)


class UrlIn(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    format: Literal["mp4", "mp3"] = "mp4"


class SettingsIn(BaseModel):
    cookies_from_browser: str | None = None
    use_cookiefile: bool | None = None
    impersonate: bool | None = None


class CookiesIn(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)


def _job_or_404(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="That download is no longer in the list.")
    return job


@app.get("/api/health")
def health() -> dict:
    report = config.tool_report()
    return {
        "ok": bool(report["ready"]),
        "tools": report,
        "settings": config.load_settings(),
        "platforms": ["instagram", "youtube"],
        "formats": ["mp4", "mp3"],
        "port_scope": "localhost only",
        "mode": "jobs",
    }


@app.get("/api/history")
def list_history(platform: str | None = None, q: str | None = None) -> dict:
    from . import storage

    try:
        rows = storage.load_jobs(
            platform=platform if platform in ("instagram", "youtube") else None,
            q=q,
        )
    except Exception:  # noqa: BLE001 - a missing/unreadable db is an empty history
        rows = []
    return {"count": len(rows), "history": rows}


@app.post("/api/history/{job_id}/retry")
def retry_from_history(job_id: str) -> dict:
    from . import storage

    try:
        rows = storage.load_jobs()
    except Exception:  # noqa: BLE001
        rows = []
    record = next((r for r in rows if r["id"] == job_id), None)
    if not record:
        raise HTTPException(status_code=404, detail="That download isn't in the history.")
    return manager.create(record["url"], record.get("format") or "mp4").to_dict()


@app.delete("/api/history/{job_id}")
def delete_history_row(job_id: str) -> dict:
    from . import storage

    if not next((r for r in storage.load_jobs() if r["id"] == job_id), None):
        raise HTTPException(status_code=404, detail="That download isn't in the history.")
    storage.delete_job(job_id)
    return {"deleted": job_id}


@app.post("/api/jobs", status_code=202)
def create_job(body: UrlIn) -> dict:
    try:
        url = extractor.normalize_url(body.url)
    except extractor.InvalidUrl as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return manager.create(url, body.format).to_dict()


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


@app.get("/api/jobs")
def list_jobs() -> dict:
    return {"jobs": [job.to_dict() for job in manager.list()]}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return _job_or_404(job_id).to_dict()


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str) -> dict:
    if not manager.delete(job_id):
        raise HTTPException(status_code=404, detail="That download is no longer in the list.")
    return {"deleted": job_id}


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict:
    job = manager.cancel(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="That download is no longer in the list.")
    return job.to_dict()


@app.get("/api/jobs/{job_id}/files/{index}")
def get_file(job_id: str, index: int) -> FileResponse:
    job = _job_or_404(job_id)
    item = job.file_at(index)
    if not item:
        raise HTTPException(status_code=404, detail="That file isn't ready yet.")
    path = Path(item["path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="The MP4 was deleted from the downloads folder.")
    media_type = "audio/mpeg" if path.suffix.lower() == ".mp3" else "video/mp4"
    return FileResponse(path, media_type=media_type, filename=item["name"])


@app.post("/api/jobs/{job_id}/reveal")
def reveal_job(job_id: str) -> dict:
    job = _job_or_404(job_id)
    target = Path(job.files[0]["path"]).parent if job.files else config.DOWNLOADS_DIR
    opened = _open_folder(target)
    return {"opened": str(target), "supported": opened}


@app.get("/api/settings")
def get_settings() -> dict:
    return {"settings": config.load_settings(), "tools": config.tool_report()}


@app.put("/api/settings")
def put_settings(body: SettingsIn) -> dict:
    if body.cookies_from_browser and body.cookies_from_browser not in config.BROWSERS:
        raise HTTPException(status_code=422, detail="Unknown browser name.")
    saved = config.save_settings(body.model_dump(exclude_none=True))
    return {"settings": saved, "tools": config.tool_report()}


@app.post("/api/cookies")
def save_cookies(body: CookiesIn) -> dict:
    text = body.text.strip()
    if "\t" not in text and not text.startswith("#"):
        raise HTTPException(
            status_code=422,
            detail="That doesn't look like a Netscape cookies.txt file (tabs between fields).",
        )
    config.COOKIES_FILE.write_text(text + "\n", encoding="utf-8")
    config.save_settings({"use_cookiefile": True})
    return {"saved": True, "lines": len(text.splitlines()), "tools": config.tool_report()}


@app.delete("/api/cookies")
def delete_cookies() -> dict:
    try:
        config.COOKIES_FILE.unlink(missing_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not delete cookies.txt: {exc}") from exc
    config.save_settings({"use_cookiefile": False})
    return {"deleted": True, "tools": config.tool_report()}


def _open_folder(target: Path) -> bool:
    """Reveal a folder in the OS file manager. Local app, so this is safe."""
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
            return True
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(target)])
        return True
    except (OSError, subprocess.SubprocessError):
        return False


# Registered last so every /api route above wins over the static handler.
app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="frontend")
