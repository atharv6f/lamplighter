"""Phoenix asked for a span: every answer that is not a plain yes or no."""

import asyncio

import httpx
import pytest

from lamplighter.adapters.phoenix import PhoenixViewer
from lamplighter.ports import Failure

SPAN = "a" * 16


def asked(
    answer: httpx.Response | Exception, setting: str = "http://127.0.0.1:6006"
) -> tuple[bool | Failure, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return asyncio.run(PhoenixViewer(setting, http).holds(SPAN)), seen


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(503),
        httpx.Response(302, headers={"Location": "http://example.com"}),
        httpx.ReadError("made up break"),
    ],
)
def test_a_phoenix_that_does_not_answer_200_may_answer_later(
    answer: httpx.Response | Exception,
) -> None:
    failed, seen = asked(answer)
    assert isinstance(failed, Failure) and failed.kind == "transient"
    assert "made up" not in failed.message
    # A redirect is not followed.
    assert [request.url.host for request in seen] == ["127.0.0.1"]


def test_a_phoenix_that_is_not_running_is_unavailable() -> None:
    failed, _ = asked(httpx.ConnectError("made up refusal"))
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
    assert failed.message == "Nothing listens at Phoenix's address."


@pytest.mark.parametrize(
    "body", [b"", b"not JSON", b"[]", b'{"data": "s0"}', b'{"data": {}}']
)
def test_an_answer_that_cannot_be_read_is_never_taken_for_a_no(body: bytes) -> None:
    failed, _ = asked(httpx.Response(200, content=body))
    assert isinstance(failed, Failure) and failed.kind == "fatal"


def test_a_look_that_failed_inside_phoenix_is_never_taken_for_a_no() -> None:
    body = b'{"data": {"s0": null}, "errors": [{"message": "database is locked"}]}'
    failed, _ = asked(httpx.Response(200, content=body))
    assert isinstance(failed, Failure) and failed.kind == "transient"
    assert failed.message == "Phoenix could not look for it."


def test_a_phoenix_too_slow_is_a_timeout() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    http = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    failed = asyncio.run(PhoenixViewer("http://127.0.0.1:6006", http).holds(SPAN))
    assert isinstance(failed, Failure) and failed.kind == "timeout"
    assert failed.message == "Phoenix did not answer within 2 seconds."


def test_a_phoenix_off_this_mac_is_never_asked() -> None:
    failed, seen = asked(httpx.Response(200), setting="http://example.com:6006")
    assert isinstance(failed, Failure) and failed.kind == "fatal"
    assert seen == []


@pytest.mark.parametrize("odd", ["../../made-up", "a b", "a?b", "", "a" * 201, 7, None])
def test_only_an_id_goes_into_the_page_of_a_chat(odd: object) -> None:
    def page(project: object, session: object) -> str | None | Failure:
        span = {"project": {"id": project}, "trace": {"session": {"id": session}}}
        answer = httpx.Response(200, json={"data": {"s0": span}})
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: answer))
        viewer = PhoenixViewer("http://127.0.0.1:6006", http)
        return asyncio.run(viewer.chat_page(SPAN))

    assert page("UHJvag==", "U2Vzcw==") == "/projects/UHJvag==/sessions/U2Vzcw=="
    for failed in (page(odd, "U2Vzcw=="), page("UHJvag==", odd)):
        assert isinstance(failed, Failure) and failed.kind == "fatal"
