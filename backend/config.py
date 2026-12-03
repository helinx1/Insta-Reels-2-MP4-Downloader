"""Paths, persisted settings and detection of the external tools we shell out to."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"

# Allow overriding storage locations via env so the app can run in a container
# with persisted volumes (see docker-compose.yml).
DATA_DIR = Path(os.environ.get("DATA_DIR", str(ROOT)).strip() or str(ROOT))
DOWNLOADS_DIR = Path(os.environ.get("DOWNLOADS_DIR", str(ROOT / "downloads")).strip() or str(ROOT / "downloads"))
CACHE_DIR = Path(os.environ.get("CACHE_DIR", str(ROOT / ".cache")).strip() or str(ROOT / ".cache"))
SETTINGS_FILE = DATA_DIR / "settings.json"
COOKIES_FILE = DATA_DIR / "cookies.txt"
JOBS_DB = DATA_DIR / "jobs.db"

# yt-dlp's --cookies-from-browser values that we expose. Firefox is the reliable
# one on Windows; recent Chrome/Edge builds encrypt their cookie store.
BROWSERS = ["none", "firefox", "chrome", "edge", "brave", "chromium", "opera", "vivaldi"]

DEFAULT_SETTINGS: dict[str, Any] = {
    "cookies_from_browser": "none",
    "use_cookiefile": False,
    "impersonate": True,
}


def ensure_dirs() -> None:
    for directory in (DATA_DIR, DOWNLOADS_DIR, CACHE_DIR, FRONTEND_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def load_settings() -> dict[str, Any]:
    settings = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_FILE.exists():
            stored = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                settings.update({k: v for k, v in stored.items() if k in DEFAULT_SETTINGS})
    except (OSError, ValueError):
        pass
    if settings.get("cookies_from_browser") not in BROWSERS:
        settings["cookies_from_browser"] = "none"
    settings["use_cookiefile"] = bool(settings.get("use_cookiefile"))
    settings["impersonate"] = bool(settings.get("impersonate"))
    return settings


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    merged = load_settings()
    for key in DEFAULT_SETTINGS:
        if key in settings and settings[key] is not None:
            merged[key] = settings[key]
    if merged["cookies_from_browser"] not in BROWSERS:
        merged["cookies_from_browser"] = "none"
    merged["use_cookiefile"] = bool(merged["use_cookiefile"])
    merged["impersonate"] = bool(merged["impersonate"])
    SETTINGS_FILE.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged


def _tool_path(env_var: str, name: str) -> str | None:
    """Explicit path first (containers, serverless hosts), then PATH."""
    configured = os.environ.get(env_var, "").strip()
    if configured and Path(configured).exists():
        return configured
    return shutil.which(name)


def ffmpeg_path() -> str | None:
    return _tool_path("FFMPEG_PATH", "ffmpeg")


def ffprobe_path() -> str | None:
    return _tool_path("FFPROBE_PATH", "ffprobe")


def yt_dlp_version() -> str | None:
    try:
        from yt_dlp.version import __version__

        return __version__
    except ImportError:
        return None


def curl_cffi_available() -> bool:
    try:
        import curl_cffi

        return True
    except ImportError:
        return False


def tool_report() -> dict[str, Any]:
    """What the UI shows at the bottom of Settings so failures are explainable."""
    ffmpeg = ffmpeg_path()
    return {
        "yt_dlp": yt_dlp_version(),
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe_path(),
        "curl_cffi": curl_cffi_available(),
        "cookiefile": COOKIES_FILE.exists(),
        "downloads_dir": str(DOWNLOADS_DIR),
        "ready": bool(ffmpeg and ffprobe_path() and yt_dlp_version()),
    }
