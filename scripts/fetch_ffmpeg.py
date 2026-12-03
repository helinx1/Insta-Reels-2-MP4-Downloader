"""Fetch a static Linux ffmpeg into ``bin/`` for the deployment bundle.

Vercel's Python runtime ships no ffmpeg and its function bundle limit is 225 MB,
so this pulls the compact 6.1 build (about 76 MB) once at build time instead of
downloading it again on every cold start. The converter reads stream details
from ``ffmpeg -i``, so only the one binary is bundled.
"""

from __future__ import annotations

import shutil
import sys
import urllib.request
from pathlib import Path

TAG = "b6.1.1"
BASE = f"https://github.com/eugeneware/ffmpeg-static/releases/download/{TAG}"
TARGET = Path(__file__).resolve().parent.parent / "bin"
WANTED = {
    "ffmpeg": (f"{BASE}/ffmpeg-linux-x64", TARGET / "ffmpeg"),
}


def _prune() -> None:
    """A restored Vercel build cache still holds ffprobe; the bundle has no use for it."""
    stale = TARGET / "ffprobe"
    if stale.is_file():
        stale.unlink()
        print("removed stale ffprobe from bin/")


def main() -> int:
    _prune()
    if all(path.is_file() for _, path in WANTED.values()):
        print("ffmpeg build already present")
        return 0

    TARGET.mkdir(parents=True, exist_ok=True)
    for name, (url, path) in WANTED.items():
        if path.is_file():
            continue
        try:
            with urllib.request.urlopen(url, timeout=300) as response, path.open("wb") as sink:
                shutil.copyfileobj(response, sink)
        except OSError as exc:
            print(f"could not fetch {name}: {exc}", file=sys.stderr)
            return 1
        path.chmod(0o755)
        print(f"{name}: {path.stat().st_size // 1048576} MB")

    missing = [name for name, (_, path) in WANTED.items() if not path.is_file()]
    if missing:
        print(f"missing after download: {', '.join(missing)}", file=sys.stderr)
        return 1
    print("ffmpeg build ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
