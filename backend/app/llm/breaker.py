"""A per-provider circuit breaker: 3 failures within 60 s -> skip that provider for 2 minutes, then try it again.
In memory and per process: this is one local app, not a cluster.
LLM_BREAKER_FAILURES / LLM_BREAKER_WINDOW_S / LLM_BREAKER_COOLDOWN_S change the numbers."""
from __future__ import annotations

import time
from collections import defaultdict

from ..config import settings


class Breaker:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._open_until: dict[str, float] = {}

    def retry_in(self, name: str) -> float:
        return max(0.0, self._open_until.get(name, 0.0) - self.clock())

    def allow(self, name: str) -> bool:
        return self.retry_in(name) == 0

    def failure(self, name: str) -> None:
        now = self.clock()
        recent = [t for t in self._failures[name] if now - t < settings.llm_breaker_window_s] + [now]
        self._failures[name] = recent
        if len(recent) >= settings.llm_breaker_failures:
            self._open_until[name] = now + settings.llm_breaker_cooldown_s
            self._failures[name] = []

    def success(self, name: str) -> None:
        self._failures.pop(name, None)
        self._open_until.pop(name, None)


breaker = Breaker()
