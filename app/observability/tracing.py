import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Literal

import httpx
from langfuse import Langfuse

from app.config import Settings
from app.extraction.client import ChatMessage, LLMCall

LangfuseStatus = Literal["ok", "unreachable", "disabled"]

HEALTH_PATH = "/api/public/health"

logger = logging.getLogger(__name__)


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


class SpanHandle:
    def set_output(self, output: object) -> None:
        pass


class TraceHandle:
    trace_id: str | None = None

    def update(self, *, output: dict[str, str], tags: list[str]) -> None:
        pass


class Tracer:
    """One trace per document, one span per pipeline step (PRD §4.10.12).

    Holds the Langfuse client, created only when host and both keys are set. Spans and
    generations are still no-ops, so trace_id is None.
    """

    def __init__(self, settings: Settings, probe: LangfuseHealthProbe | None = None) -> None:
        self._settings = settings
        self._probe = probe or LangfuseHealthProbe(settings.langfuse_host)
        self._client: Langfuse | None = None
        secret_key = settings.langfuse_secret_key.get_secret_value()
        if settings.langfuse_host and settings.langfuse_public_key and secret_key:
            self._client = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=secret_key,
                base_url=settings.langfuse_host,
            )

    @property
    def client(self) -> Langfuse | None:
        return self._client

    def is_reachable(self) -> bool:
        return self._client is not None and self._probe.status() == "ok"

    @contextmanager
    def trace(
        self, name: str, *, metadata: dict[str, str], tags: list[str]
    ) -> Iterator[TraceHandle]:
        yield TraceHandle()

    @contextmanager
    def span(self, name: str, *, input: object | None = None) -> Iterator[SpanHandle]:
        yield SpanHandle()

    def generation(
        self,
        name: str,
        *,
        model: str,
        prompt_version: str,
        input: list[ChatMessage],
        call: LLMCall,
        cost: Decimal,
        error: str | None,
    ) -> None:
        pass

    def flush(self) -> None:
        if self._client is None:
            return
        try:
            self._client.flush()
        except Exception as error:
            logger.warning("langfuse_error", extra={"operation": "flush", "error": str(error)})


def trace_url(settings: Settings, trace_id: str | None) -> str | None:
    if not trace_id or not settings.langfuse_project_id:
        return None
    base = settings.langfuse_ui_url.rstrip("/")
    return f"{base}/project/{settings.langfuse_project_id}/traces/{trace_id}"
