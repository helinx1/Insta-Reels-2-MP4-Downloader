"""Vercel entrypoint for the stateless, one-request version of the API.

Vercel mounts the deployment read-only apart from /tmp, and imports this file
before anything else, so the storage paths are set here before the app is
imported. The import is dynamic because those paths must exist first.
"""

from __future__ import annotations

import os
import sys
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STORAGE = Path("/tmp/reel-to-mp4")
os.environ.setdefault("DATA_DIR", str(STORAGE))
os.environ.setdefault("DOWNLOADS_DIR", str(STORAGE / "downloads"))
os.environ.setdefault("CACHE_DIR", str(STORAGE / "cache"))

# scripts/fetch_ffmpeg.py puts the binaries here during the deployment build.
BUNDLED_FFMPEG = ROOT / "bin" / "ffmpeg"
BUNDLED_FFPROBE = ROOT / "bin" / "ffprobe"
if BUNDLED_FFMPEG.is_file():
    os.environ.setdefault("FFMPEG_PATH", str(BUNDLED_FFMPEG))
    os.environ.setdefault("FFPROBE_PATH", str(BUNDLED_FFPROBE))

app = import_module("backend.serverless").app
