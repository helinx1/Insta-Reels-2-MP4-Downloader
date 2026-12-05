"""Per-client rate limiting for the public API."""

from __future__ import annotations

import os
import time
from collections import deque
from collections.abc import Mapping

WINDOW_SECONDS = 60.0
# A long-lived instance only needs to remember recent callers; past this many the
# prune pass drops everyone whose window has already emptied.
MAX_TRACKED_CLIENTS = 4096


def limit_from_env(default: int) -> int:
    """RATE_LIMIT_PER_MINUTE wins when set; nonsense or absence uses the default."""
    raw = os.environ.get("RATE_LIMIT_PER_MINUTE", "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


def client_key(headers: Mapping[str, str], peer: str | None) -> str:
    """A hosted proxy appends the real caller to X-Forwarded-For, so the last hop wins."""
    forwarded = headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    if hops:
        return hops[-1]
    real_ip = headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return peer or "unknown"


class SlidingWindow:
    """Allows at most ``limit`` calls per client in any ``window`` seconds."""

    def __init__(
        self,
        limit: int,
        window: float = WINDOW_SECONDS,
        max_clients: int = MAX_TRACKED_CLIENTS,
    ) -> None:
        self.limit = limit
        self.window = window
        self.max_clients = max_clients
        self._hits: dict[str, deque[float]] = {}

    @property
    def tracked(self) -> int:
        return len(self._hits)

    def allow(self, key: str, now: float | None = None) -> bool:
        """True when this call fits. A limit of zero or less disables the check."""
        if self.limit <= 0:
            return True
        moment = time.time() if now is None else now
        hits = self._hits.setdefault(key, deque())
        while hits and moment - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(moment)
        if len(self._hits) > self.max_clients:
            self._prune(moment)
        return True

    def _prune(self, now: float) -> None:
        for key, hits in list(self._hits.items()):
            if not hits or now - hits[-1] > self.window:
                del self._hits[key]
