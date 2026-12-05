"""Instagram and YouTube URL validation and normalisation.

Everything the user pastes goes through `normalize_url`, so the downloader only
ever sees a canonical link: `https://www.instagram.com/<kind>/<code>/` or
`https://www.youtube.com/watch?v=<id>`.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit, urlunsplit

INSTAGRAM_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "l.instagram.com",
    "instagr.am",
    "www.instagr.am",
    "ig.me",
}

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

POST_KINDS = {"reel": "reel", "reels": "reel", "p": "p", "tv": "tv"}
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,64}$")
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_PATH_KINDS = {"shorts", "live", "embed", "v"}


class InvalidUrl(ValueError):
    """Raised with a message that is safe to show directly in the UI."""


def _bare_host(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def _normalize_youtube(parts, segments: list[str]) -> str:
    host = (parts.hostname or "").lower()
    bare = _bare_host(host)

    candidate = ""
    if bare in ("youtu.be",):
        candidate = segments[0] if segments else ""
    elif bare == "youtube-nocookie.com" or (segments and segments[0] == "embed"):
        if len(segments) >= 2:
            candidate = segments[1]
    elif segments and segments[0] == "watch":
        candidate = (parse_qs(parts.query).get("v") or [""])[0]
    elif segments and segments[0] in YOUTUBE_PATH_KINDS and len(segments) >= 2:
        candidate = segments[1]

    if segments and segments[0] == "playlist":
        raise InvalidUrl("That's a YouTube playlist. Paste a single video or Short link instead.")
    if segments and segments[0] in ("channel", "c", "user", "results", "feed"):
        raise InvalidUrl("That link points at a YouTube channel or search, not one video.")
    if segments and segments[0].startswith("@"):
        raise InvalidUrl("That link points at a YouTube channel, not one video.")

    if not candidate:
        raise InvalidUrl(
            "That YouTube link isn't a single video. Expected something like "
            "https://www.youtube.com/watch?v=VIDEOID or https://youtu.be/VIDEOID"
        )
    if not YOUTUBE_ID_RE.match(candidate):
        raise InvalidUrl("That YouTube video ID looks incomplete. Copy the link from the Share menu.")
    return f"https://www.youtube.com/watch?v={candidate}"


def normalize_url(raw: str) -> str:
    text = (raw or "").strip().strip("\"'<>").strip()
    if not text:
        raise InvalidUrl("Paste an Instagram reel or YouTube link first.")

    lowered = text.lower()
    if lowered.startswith(("magnet:", "file:", "javascript:", "data:")):
        raise InvalidUrl("That doesn't look like an Instagram or YouTube link.")

    if "://" not in text:
        text = "https://" + text.lstrip("/")

    parts = urlsplit(text)
    if parts.scheme not in ("http", "https"):
        raise InvalidUrl("Only http and https links are supported.")

    host = (parts.hostname or "").lower()
    bare = _bare_host(host)

    if host in YOUTUBE_HOSTS or bare in YOUTUBE_HOSTS:
        segments = [segment for segment in parts.path.split("/") if segment]
        return _normalize_youtube(parts, segments)

    if host not in INSTAGRAM_HOSTS and bare not in INSTAGRAM_HOSTS:
        raise InvalidUrl(
            "That link isn't from Instagram or YouTube. Copy the link from the app's Share menu."
        )

    segments = [segment for segment in parts.path.split("/") if segment]
    if not segments:
        raise InvalidUrl("That link points at Instagram's home page, not a reel.")

    if segments[0] == "stories":
        raise InvalidUrl("Stories and highlights aren't supported. Paste a reel or post link instead.")

    if segments[0] == "share":
        token = segments[2] if len(segments) > 2 else ""
        if not token:
            raise InvalidUrl("That share link is incomplete. Open the reel in Instagram and copy the link again.")
        path = "/" + "/".join(segments[:3])
        return urlunsplit(("https", "www.instagram.com", path + "/", "", ""))

    for index, segment in enumerate(segments):
        kind = POST_KINDS.get(segment.lower())
        if not kind or index + 1 >= len(segments):
            continue
        code = segments[index + 1]
        if CODE_RE.match(code):
            return f"https://www.instagram.com/{kind}/{code}/"

    raise InvalidUrl(
        "That Instagram link isn't a reel or a video post. Expected something like "
        "https://www.instagram.com/reel/ABC123xyz/"
    )


def platform_of(url: str) -> str:
    """Which site a canonical URL belongs to."""
    host = (urlsplit(url).hostname or "").lower()
    bare = _bare_host(host)
    return "youtube" if host in YOUTUBE_HOSTS or bare in YOUTUBE_HOSTS else "instagram"
