"""Pruebas unitarias del limitador de tasa y extracción segura de IP (R-21)."""
from types import SimpleNamespace

from app.modules.identidad.rate_limit import (
    SlidingWindowRateLimiter,
    client_ip_from_request,
)


def test_sliding_window_blocks_after_limit_and_recovers_after_window():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(max_attempts=3, window_seconds=60, clock=lambda: now[0])

    for _ in range(3):
        allowed, retry_after = limiter.check_and_record("1.2.3.4:user")
        assert allowed and retry_after == 0

    allowed, retry_after = limiter.check_and_record("1.2.3.4:user")
    assert not allowed and retry_after == 60

    now[0] += 61.0
    allowed, retry_after = limiter.check_and_record("1.2.3.4:user")
    assert allowed and retry_after == 0


def test_client_ip_ignores_x_forwarded_for_unless_trusted_proxy():
    req = SimpleNamespace(
        headers={"x-forwarded-for": "198.51.100.7, 10.0.0.2"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert client_ip_from_request(req, trusted_proxy=False) == "127.0.0.1"
    assert client_ip_from_request(req, trusted_proxy=True) == "198.51.100.7"
