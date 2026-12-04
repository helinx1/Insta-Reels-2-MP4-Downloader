"""Download a post's media with yt-dlp and hand the files to the converter."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL

from . import config


class DownloadCancelled(Exception):
    """The user pressed Stop."""


class DownloadError(RuntimeError):
    """Download failed; the message is meant for the UI."""


class _QuietLogger:
    def debug(self, message: str) -> None:
        pass

    def info(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass


def friendly_error(message: str) -> str:
    """Map yt-dlp's terse failures onto something actionable."""
    text = (message or "").lower()

    if "login" in text or "empty media response" in text or "registered users" in text or "restricted" in text:
        return (
            "Instagram wants a logged-in session for this reel. Open Settings and add browser cookies "
            "(Firefox works best on Windows), then retry."
        )
    if "429" in text or "too many requests" in text or "rate" in text:
        return "Instagram is rate-limiting this computer. Add cookies in Settings, or wait a few minutes and retry."
    if "private" in text:
        return "This post is from a private account. Use cookies from an account that already follows it."
    if "not available" in text or "404" in text or "deleted" in text:
        return "Instagram says this post is unavailable — it may be deleted, region-locked or moved."
    if "unsupported url" in text:
        return "That link isn't a reel yt-dlp can read. Use Share → Copy link inside Instagram and paste that."
    if "timed out" in text or "timeout" in text or "connection" in text or "resolve host" in text:
        return "Couldn't reach Instagram. Check the internet connection and try again."
    return ""


def clean_error(message: str) -> str:
    text = re.sub(r"^ERROR:\s*", "", (message or "").strip())
    text = re.split(r";\s*please report this issue", text)[0]
    return text.strip() or "The download failed for an unknown reason."


def _impersonate_target() -> Any:
    try:
        from yt_dlp.networking.impersonate import ImpersonateTarget

        return ImpersonateTarget.from_str("chrome")
    except ImportError:
        return None


def _build_options(job, settings: dict[str, Any], workdir: Path) -> dict[str, Any]:
    options: dict[str, Any] = {
        # Prefer the MP4/H.264 pairing Instagram usually serves; fall back to anything.
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        # Prefer streams that need no transcode (H.264 + AAC in an MP4 container)
        # so the converter can remux instead of re-encoding.
        "format_sort": ["vcodec:h264", "acodec:aac", "ext:mp4"],
        "concurrent_fragment_downloads": 4,
        "http_chunk_size": 10 * 1024 * 1024,
        "merge_output_format": "mp4",
        "outtmpl": str(workdir / "%(autonumber)02d.%(ext)s"),
        "paths": {"home": str(workdir)},
        "noplaylist": False,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "consoletitle": False,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 25,
        "windowsfilenames": True,
        "restrictfilenames": False,
        "ignoreerrors": False,
        "logger": _QuietLogger(),
        "progress_hooks": [_make_hook(job)],
    }

    # yt-dlp looks for ffmpeg on PATH only, so point it at the binary we found.
    ffmpeg = config.ffmpeg_path()
    if ffmpeg:
        options["ffmpeg_location"] = str(Path(ffmpeg).parent)

    if settings.get("use_cookiefile") and config.COOKIES_FILE.exists():
        options["cookiefile"] = str(config.COOKIES_FILE)

    browser = settings.get("cookies_from_browser") or "none"
    if browser != "none" and browser in config.BROWSERS:
        options["cookiesfrombrowser"] = (browser,)

    if settings.get("impersonate"):
        target = _impersonate_target()
        if target is not None:
            options["impersonate"] = target

    return options


def _make_hook(job):
    def hook(status: dict[str, Any]) -> None:
        if job.cancel_event.is_set():
            raise DownloadCancelled()

        info = status.get("info_dict") or {}
        if info:
            job.set_meta(
                title=info.get("title"),
                uploader=info.get("uploader") or info.get("channel"),
                thumbnail=info.get("thumbnail"),
                duration=info.get("duration"),
            )

        total_entries = info.get("n_entries") or 1
        index = info.get("playlist_index") or 1
        span = 1.0 / max(int(total_entries), 1)
        offset = (int(index) - 1) * span

        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            done = status.get("downloaded_bytes") or 0
            job.set_transfer(done, total)
            fraction = (done / total) if total else 0.0
            job.set_progress(
                f"Downloading {index}/{total_entries}" if total_entries > 1 else "Downloading",
                (offset + fraction * span) * 0.85,
            )
        elif status.get("status") == "finished":
            job.set_progress("Processing", (offset + span) * 0.85)

    return hook


def run(job, settings: dict[str, Any], workdir: Path) -> dict[str, Any]:
    """One download attempt; retried once without impersonation if that was the problem."""
    attempts = [settings]
    if settings.get("impersonate"):
        attempts.append({**settings, "impersonate": False})

    last_error: DownloadError | None = None
    for index, attempt in enumerate(attempts):
        try:
            return _attempt(job, attempt, workdir)
        except DownloadCancelled:
            raise
        except DownloadError as exc:
            last_error = exc
            text = str(exc).lower()
            retryable = index == 0 and ("impersonat" in text or "curl_cffi" in text or "curl-cffi" in text)
            if not retryable:
                raise
    raise last_error or DownloadError("The download failed for an unknown reason.")


def _attempt(job, settings: dict[str, Any], workdir: Path) -> dict[str, Any]:
    options = _build_options(job, settings, workdir)
    try:
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(job.url, download=True)
    except DownloadCancelled:
        raise
    except Exception as exc:
        if job.cancel_event.is_set():
            raise DownloadCancelled() from None
        raise DownloadError(clean_error(str(exc))) from exc

    if job.cancel_event.is_set():
        raise DownloadCancelled()
    if not info:
        raise DownloadError("Instagram returned no media for this link.")

    entries = [entry for entry in (info.get("entries") or [info]) if entry]
    files: list[Path] = []
    for entry in entries:
        candidate = entry.get("filepath") or entry.get("_filename") or entry.get("requested_downloads", [{}])[0].get("filepath")
        if candidate and Path(candidate).exists():
            files.append(Path(candidate))

    if not files:
        files = sorted(
            path for path in workdir.glob("*") if path.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov", ".m4v")
        )
    if not files:
        raise DownloadError("Instagram didn't return a video file. The post may be image-only or require cookies.")

    first = entries[0]
    return {
        "files": files,
        "title": info.get("title") or first.get("title") or "Instagram video",
        "uploader": info.get("uploader") or info.get("channel") or first.get("uploader"),
        "thumbnail": info.get("thumbnail") or first.get("thumbnail"),
        "duration": info.get("duration") or first.get("duration"),
    }
