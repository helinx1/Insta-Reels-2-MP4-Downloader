"""Turn whatever yt-dlp produced into a plain, playable MP4.

Already H.264/AAC -> lossless stream copy (instant). Anything else (HEVC, VP9,
AV1, Opus) -> libx264 + AAC so the file opens everywhere.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import config

ProgressFn = Callable[[float], None]

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)")
_STREAM_RE = re.compile(r"Stream #\d+:\d+.*?: (Video|Audio): (\w+)")
_SIZE_RE = re.compile(r"(?<![\dx])(\d{2,5})x(\d{2,5})(?![\dx])")


class ConversionError(RuntimeError):
    """Raised with a message suitable for the UI."""


def _require_ffmpeg() -> str:
    ffmpeg = config.ffmpeg_path()
    if not ffmpeg:
        raise ConversionError(
            "ffmpeg was not found on PATH. Install it (winget install Gyan.FFmpeg) and restart the app."
        )
    return ffmpeg


def inspect(path: Path) -> dict:
    """Read the stream layout from `ffmpeg -i`, which needs no ffprobe beside it.

    ffmpeg only prints that banner when it has no output file to write, and exits
    non-zero afterwards, so stderr carries the result here rather than an error.
    """
    ffmpeg = _require_ffmpeg()
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    banner = proc.stderr or ""
    # Keep the whole line: the codec name, the resolution and the pixel format
    # all sit on it, and only one of those is inside the bare regex match.
    streams = [(match, line) for line in banner.splitlines() if (match := _STREAM_RE.search(line))]
    video = next((pair for pair in streams if pair[0].group(1) == "Video"), None)
    audio = next((pair for pair in streams if pair[0].group(1) == "Audio"), None)
    if video is None and not streams:
        tail = " ".join(banner.strip().splitlines()[-2:])[:300]
        raise ConversionError(f"ffmpeg could not read the downloaded file: {tail or 'no output'}")

    duration = 0.0
    stamped = _DURATION_RE.search(banner)
    if stamped:
        hours, minutes, seconds = stamped.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    size = _SIZE_RE.search(video[1]) if video else None
    return {
        "has_video": video is not None,
        "vcodec": video[0].group(2) if video else None,
        "acodec": audio[0].group(2) if audio else None,
        "width": int(size.group(1)) if size else 0,
        "height": int(size.group(2)) if size else 0,
        "duration": duration,
    }


def _mp3_command(ffmpeg: str, src: Path, dst: Path) -> list[str]:
    """The one ffmpeg call that turns any downloaded audio into MP3."""
    return [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-vn",
        "-map",
        "a:0",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(dst),
    ]


def to_mp3(src: Path, dst: Path, on_progress: ProgressFn | None = None) -> dict:
    """Extract the first audio stream as a 192 kbps MP3."""
    ffmpeg = _require_ffmpeg()
    info = inspect(src)
    if not info["acodec"]:
        raise ConversionError("This video has no audio track to save.")

    proc = subprocess.run(
        _mp3_command(ffmpeg, src, dst),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        tail = " ".join((proc.stderr or "").strip().splitlines()[-3:])[:300]
        raise ConversionError(f"ffmpeg could not write the MP3: {tail or 'no output'}")
    if on_progress:
        on_progress(1.0)
    return {
        "mode": "audio",
        "size": dst.stat().st_size,
        "duration": info["duration"],
        "width": 0,
        "height": 0,
        "vcodec": None,
        "acodec": "mp3",
        "has_video": False,
    }


def to_mp4(src: Path, dst: Path, on_progress: ProgressFn | None = None) -> dict:
    ffmpeg = _require_ffmpeg()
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
