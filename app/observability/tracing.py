import time
from collections.abc import Callable
from typing import Literal

import httpx

LangfuseStatus = Literal["ok", "unreachable", "disabled"]

HEALTH_PATH = "/api/public/health"


class LangfuseHealthProbe:
    """Checks the Langfuse web health endpoint (D-011) and caches the answer."""

    def __init__(
        self,
        host: str,
        *,
        timeout_seconds: float = 2.0,
        cache_seconds: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._host = host.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._cache_seconds = cache_seconds
        self._transport = transport
        self._clock = clock
        self._cached: tuple[float, LangfuseStatus] | None = None

    def status(self) -> LangfuseStatus:
        if not self._host:
            return "disabled"
        now = self._clock()
        if self._cached is not None and now - self._cached[0] < self._cache_seconds:
            return self._cached[1]
        result = self._probe()
        self._cached = (now, result)
        return result

    def _probe(self) -> LangfuseStatus:
        try:
            with httpx.Client(timeout=self._timeout_seconds, transport=self._transport) as client:
                response = client.get(f"{self._host}{HEALTH_PATH}")
        except httpx.HTTPError:
            return "unreachable"
        return "ok" if response.status_code == httpx.codes.OK else "unreachable"
