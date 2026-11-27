import httpx

from app.observability.tracing import HEALTH_PATH, LangfuseHealthProbe


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def counting_transport(status_code: int, calls: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status_code)

    return httpx.MockTransport(handler)


def test_empty_host_is_disabled_without_a_request() -> None:
    calls: list[httpx.Request] = []
    probe = LangfuseHealthProbe("", transport=counting_transport(200, calls))

    assert probe.status() == "disabled"
    assert calls == []


def test_200_on_the_health_path_is_ok() -> None:
    calls: list[httpx.Request] = []
    probe = LangfuseHealthProbe("http://langfuse:3001/", transport=counting_transport(200, calls))

    assert probe.status() == "ok"
    assert str(calls[0].url) == f"http://langfuse:3001{HEALTH_PATH}"


def test_503_is_unreachable() -> None:
    probe = LangfuseHealthProbe("http://langfuse:3001", transport=counting_transport(503, []))

    assert probe.status() == "unreachable"


def test_connection_error_is_unreachable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    probe = LangfuseHealthProbe("http://langfuse:3001", transport=httpx.MockTransport(refuse))

    assert probe.status() == "unreachable"


def test_result_is_cached_for_30_seconds() -> None:
    calls: list[httpx.Request] = []
    clock = FakeClock()
    probe = LangfuseHealthProbe(
        "http://langfuse:3001", transport=counting_transport(200, calls), clock=clock
    )

    probe.status()
    clock.now = 29.9
    probe.status()
    assert len(calls) == 1

    clock.now = 30.0
    probe.status()
    assert len(calls) == 2
