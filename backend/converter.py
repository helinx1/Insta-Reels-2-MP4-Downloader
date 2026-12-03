"""Turn whatever yt-dlp produced into a plain, playable MP4.

Already H.264/AAC -> lossless stream copy (instant). Anything else (HEVC, VP9,
AV1, Opus) -> libx264 + AAC so the file opens everywhere.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import config

ProgressFn = Callable[[float], None]


class ConversionError(RuntimeError):
    """Raised with a message suitable for the UI."""


def _require_tools() -> tuple[str, str]:
    ffmpeg = config.ffmpeg_path()
    ffprobe = config.ffprobe_path()
    if not ffmpeg or not ffprobe:
        raise ConversionError(
            "ffmpeg was not found on PATH. Install it (winget install Gyan.FFmpeg) and restart the app."
        )
    return ffmpeg, ffprobe


def inspect(path: Path) -> dict:
    _, ffprobe = _require_tools()
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise ConversionError(f"ffprobe could not read the downloaded file: {proc.stderr.strip()[:300]}")

    try:
        data = json.loads(proc.stdout or "{}")
    except ValueError as exc:
        raise ConversionError("ffprobe returned unreadable output.") from exc

    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    raw_duration = data.get("format", {}).get("duration") or (video or {}).get("duration")
    try:
        duration = float(raw_duration or 0)
    except (TypeError, ValueError):
        duration = 0.0

    return {
        "has_video": video is not None,
        "vcodec": (video or {}).get("codec_name"),
        "acodec": (audio or {}).get("codec_name"),
        "width": int((video or {}).get("width") or 0),
        "height": int((video or {}).get("height") or 0),
        "duration": duration,
    }


def to_mp4(src: Path, dst: Path, on_progress: ProgressFn | None = None) -> dict:
    ffmpeg, _ = _require_tools()
    info = inspect(src)
    if not info["has_video"]:
        raise ConversionError("This post has no video in it — only images.")

    copy_video = info["vcodec"] == "h264"
    copy_audio = info["acodec"] in (None, "aac")

    base = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]

    if copy_video and copy_audio:
        mode = "remux"
        base += ["-c", "copy"]
    else:
        mode = "transcode"
        base += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
        if info["acodec"]:
            base += ["-c:a", "aac", "-b:a", "192k"]
        else:
            base += ["-an"]

    # `-movflags +faststart` goes last (output option); progress flags must also
    # sit before the output path, otherwise ffmpeg treats them as a filename.
    base += ["-movflags", "+faststart"]

    if mode == "remux":
        command = [*base, str(dst)]
        proc = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
        )
        if proc.returncode != 0 or not dst.exists():
            raise ConversionError(f"ffmpeg could not write the MP4: {proc.stderr.strip()[:300]}")
        if on_progress:
            on_progress(1.0)
    else:
        command = [*base, "-progress", "pipe:1", "-nostats", str(dst)]
        _run_with_progress(command, info["duration"], on_progress)

    if not dst.exists() or dst.stat().st_size == 0:
        raise ConversionError("ffmpeg finished without producing a file.")

    return {**info, "mode": mode, "size": dst.stat().st_size}


def _run_with_progress(command: list[str], duration: float, on_progress: ProgressFn | None) -> None:
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    if proc.stdout:
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and duration > 0:
                try:
                    seconds = int(value) / 1_000_000
                except ValueError:
                    continue
                if on_progress:
                    on_progress(max(0.0, min(0.999, seconds / duration)))
            elif key == "progress" and value == "end" and on_progress:
                on_progress(1.0)

    stderr = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        tail = " ".join(stderr.strip().splitlines()[-4:])[:300]
        raise ConversionError(f"ffmpeg failed while converting: {tail or 'no output'}")
