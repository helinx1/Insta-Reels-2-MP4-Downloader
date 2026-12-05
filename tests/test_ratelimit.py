"""Rate limiting for the public direct-download endpoint."""

from __future__ import annotations

from types import SimpleNamespace

from backend import ratelimit, serverless


def _request(ip: str = "203.0.113.7", forwarded: str | None = None):
    """Stands in for a Starlette request: the limiter only reads headers and peer."""
    headers = {"x-forwarded-for": forwarded} if forwarded else {}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=ip))


def test_limit_from_env_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)

    assert ratelimit.limit_from_env(10) == 10


def test_limit_from_env_reads_the_override(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")

    assert ratelimit.limit_from_env(10) == 3


def test_limit_from_env_ignores_nonsense(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "lots")

    assert ratelimit.limit_from_env(10) == 10


def test_client_key_prefers_the_nearest_forwarded_hop():
    headers = {"x-forwarded-for": "6.6.6.6, 203.0.113.7"}

    assert ratelimit.client_key(headers, "10.0.0.1") == "203.0.113.7"


def test_client_key_falls_back_to_real_ip_then_peer():
    assert ratelimit.client_key({"x-real-ip": "198.51.100.9"}, "10.0.0.1") == "198.51.100.9"
    assert ratelimit.client_key({}, "10.0.0.1") == "10.0.0.1"
    assert ratelimit.client_key({}, None) == "unknown"


def test_window_allows_up_to_the_limit_then_blocks():
    window = ratelimit.SlidingWindow(2)

    assert window.allow("a", now=0.0)
    assert window.allow("a", now=1.0)
    assert window.allow("a", now=2.0) is False
    assert window.allow("b", now=2.0)


def test_window_frees_the_slot_once_the_minute_passes():
    window = ratelimit.SlidingWindow(1, window=60.0)

    assert window.allow("a", now=0.0)
    assert window.allow("a", now=30.0) is False
    assert window.allow("a", now=61.0)


def test_zero_limit_disables_the_window():
    window = ratelimit.SlidingWindow(0)

    assert all(window.allow("a", now=float(i)) for i in range(100))


def test_window_drops_stale_clients_when_crowded():
    window = ratelimit.SlidingWindow(1, window=60.0, max_clients=2)
    window.allow("a", now=0.0)
    window.allow("b", now=1.0)

    window.allow("c", now=70.0)

    assert window.tracked == 1


def test_endpoint_counts_the_forwarded_client(monkeypatch):
    monkeypatch.setattr(serverless, "_limiter", ratelimit.SlidingWindow(1))

    assert serverless._rate_limited(_request(forwarded="198.51.100.1")) is False
    assert serverless._rate_limited(_request(forwarded="198.51.100.1")) is True
    assert serverless._rate_limited(_request(forwarded="198.51.100.2")) is False


def test_endpoint_uses_the_peer_without_proxy_headers(monkeypatch):
    monkeypatch.setattr(serverless, "_limiter", ratelimit.SlidingWindow(1))

    assert serverless._rate_limited(_request(ip="192.0.2.5")) is False
    assert serverless._rate_limited(_request(ip="192.0.2.5")) is True
