"""Fetch static Linux ffmpeg and ffprobe into ``bin/`` for the deployment bundle.

Vercel's Python runtime ships neither binary and its function bundle limit is
225 MB, so this pulls the compact 6.1 build (about 76 MB per binary) once at
build time instead of downloading it again on every cold start.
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
    "ffprobe": (f"{BASE}/ffprobe-linux-x64", TARGET / "ffprobe"),
}


def main() -> int:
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
