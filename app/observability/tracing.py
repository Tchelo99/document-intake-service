import logging
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from decimal import Decimal
from typing import Literal

import httpx
from langfuse import Langfuse, LangfuseGeneration, LangfuseSpan, propagate_attributes

from app.config import Settings
from app.extraction.client import ChatMessage, LLMCall

LangfuseStatus = Literal["ok", "unreachable", "disabled"]

HEALTH_PATH = "/api/public/health"
METADATA_MAX_CHARS = 200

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


Observation = LangfuseSpan | LangfuseGeneration


class SpanHandle:
    def __init__(self, tracer: "Tracer | None" = None, span: Observation | None = None) -> None:
        self._tracer = tracer
        self._span = span

    def set_output(self, output: object) -> None:
        if self._tracer is not None and self._span is not None:
            span = self._span
            self._tracer.safely("span.update", lambda: span.update(output=output))


class GenerationHandle(SpanHandle):
    def record(self, call: LLMCall, cost: Decimal, error: str | None) -> None:
        if self._tracer is None or self._span is None:
            return
        span = self._span
        usage = call.usage
        self._tracer.safely(
            "generation.update",
            lambda: span.update(
                output=call.content,
                usage_details={
                    "input": usage.input_cache_hit + usage.input_cache_miss,
                    "input_cache_hit": usage.input_cache_hit,
                    "input_cache_miss": usage.input_cache_miss,
                    "output": usage.output,
                },
                cost_details={"total": float(cost)},
                metadata={"latency_ms": call.latency_ms, "model_returned": call.model_returned},
                level="WARNING" if error else None,
                status_message=error,
            ),
        )

    def fail(self, reason: str) -> None:
        if self._tracer is not None and self._span is not None:
            span = self._span
            self._tracer.safely(
                "generation.update", lambda: span.update(level="ERROR", status_message=reason)
            )


class TraceHandle:
    def __init__(self, tracer: "Tracer | None" = None, root: Observation | None = None) -> None:
        self._tracer = tracer
        self._root = root
        self.trace_id: str | None = root.trace_id if root is not None else None

    def update(self, *, output: dict[str, str], tags: list[str]) -> None:
        if self._tracer is None or self._root is None:
            return
        root = self._root
        metadata = {key: value[:METADATA_MAX_CHARS] for key, value in output.items()}

        def apply() -> None:
            root.update(output=output)
            with propagate_attributes(tags=tags, metadata=metadata):
                pass

        self._tracer.safely("trace.update", apply)


class Tracer:
    """One trace per document, one span per pipeline step (PRD §4.7, §4.10.12).

    Enabled when the Langfuse host and both keys are set. Every SDK call is guarded: an SDK
    error is logged as langfuse_error and the handle becomes a no-op, so tracing never
    changes the pipeline result.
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
        self,
        name: str,
        *,
        metadata: dict[str, str],
        tags: list[str],
        input: object | None = None,
    ) -> Iterator[TraceHandle]:
        client = self._client
        if client is None:
            yield TraceHandle()
            return
        stack = ExitStack()
        try:
            root = stack.enter_context(
                client.start_as_current_observation(name=name, as_type="span", input=input)
            )
            stack.enter_context(
                propagate_attributes(
                    trace_name=name,
                    tags=tags,
                    metadata={key: value[:METADATA_MAX_CHARS] for key, value in metadata.items()},
                )
            )
        except Exception as error:
            self._log_error("trace.start", error)
            stack.close()
            yield TraceHandle()
            return
        try:
            yield TraceHandle(self, root)
        finally:
            self.safely("trace.end", stack.close)

    @contextmanager
    def span(self, name: str, *, input: object | None = None) -> Iterator[SpanHandle]:
        with self._observation(name, "span", input=input) as span:
            yield SpanHandle(self, span)

    @contextmanager
    def generation(
        self, name: str, *, model: str, prompt_version: str, input: list[ChatMessage]
    ) -> Iterator[GenerationHandle]:
        with self._observation(
            name, "generation", input=input, model=model, version=prompt_version
        ) as span:
            yield GenerationHandle(self, span)

    def flush(self) -> None:
        if self._client is not None:
            self.safely("flush", self._client.flush)

    def safely(self, operation: str, action: Callable[[], object]) -> None:
        try:
            action()
        except Exception as error:
            self._log_error(operation, error)

    @contextmanager
    def _observation(
        self,
        name: str,
        as_type: Literal["span", "generation"],
        *,
        input: object | None,
        model: str | None = None,
        version: str | None = None,
    ) -> Iterator[Observation | None]:
        client = self._client
        if client is None:
            yield None
            return
        stack = ExitStack()
        try:
            observation: Observation
            if as_type == "generation":
                observation = stack.enter_context(
                    client.start_as_current_observation(
                        name=name, as_type="generation", input=input, model=model, version=version
                    )
                )
            else:
                observation = stack.enter_context(
                    client.start_as_current_observation(name=name, as_type="span", input=input)
                )
        except Exception as error:
            self._log_error(f"{as_type}.start", error)
            stack.close()
            yield None
            return
        try:
            yield observation
        finally:
            self.safely(f"{as_type}.end", stack.close)

    def _log_error(self, operation: str, error: Exception) -> None:
        logger.warning("langfuse_error", extra={"operation": operation, "error": str(error)})


def trace_url(settings: Settings, trace_id: str | None) -> str | None:
    if not trace_id or not settings.langfuse_project_id:
        return None
    base = settings.langfuse_ui_url.rstrip("/")
    return f"{base}/project/{settings.langfuse_project_id}/traces/{trace_id}"
