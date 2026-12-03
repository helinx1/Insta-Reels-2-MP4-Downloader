"""Instagram URL validation and normalisation.

Everything the user pastes goes through `normalize_url`, so the downloader only
ever sees a canonical `https://www.instagram.com/<kind>/<code>/` link.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

ALLOWED_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "l.instagram.com",
    "instagr.am",
    "www.instagr.am",
    "ig.me",
}

POST_KINDS = {"reel": "reel", "reels": "reel", "p": "p", "tv": "tv"}
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,64}$")


class InvalidUrl(ValueError):
    """Raised with a message that is safe to show directly in the UI."""


def normalize_url(raw: str) -> str:
    text = (raw or "").strip().strip("\"'<>").strip()
    if not text:
        raise InvalidUrl("Paste an Instagram reel link first.")

    lowered = text.lower()
    if lowered.startswith(("magnet:", "file:", "javascript:", "data:")):
        raise InvalidUrl("That doesn't look like an Instagram link.")

    if "://" not in text:
        text = "https://" + text.lstrip("/")

    parts = urlsplit(text)
    if parts.scheme not in ("http", "https"):
        raise InvalidUrl("Only http and https links are supported.")

    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        bare = host[4:]
    else:
        bare = host
    if host not in ALLOWED_HOSTS and bare not in ALLOWED_HOSTS:
        raise InvalidUrl("That link isn't from Instagram. Copy the reel link from the app's Share menu.")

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
