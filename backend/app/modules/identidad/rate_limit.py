"""Limitador de tasa por ventana deslizante para proteger /auth/login (R-21)."""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable

from fastapi import Request


class SlidingWindowRateLimiter:
    """Limita intentos por clave dentro de una ventana móvil en memoria."""

    def __init__(
        self,
        max_attempts: int = 10,
        window_seconds: int = 60,
        *,
        clock: Callable[[], float] = time.monotonic,
    ):
        if max_attempts < 1 or window_seconds < 1:
            raise ValueError("max_attempts y window_seconds deben ser >= 1")
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = {}

    def check_and_record(self, key: str) -> tuple[bool, int]:
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._events.get(key)
            if bucket is None:
                bucket = deque()
                self._events[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_attempts:
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)


def client_ip_from_request(request: Request, *, trusted_proxy: bool = False) -> str:
    if trusted_proxy:
        forwarded = request.headers.get("x-forwarded-for", "").strip()
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
