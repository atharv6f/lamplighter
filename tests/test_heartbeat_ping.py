"""The heartbeat ping to Healthchecks.io, and the health check of Phoenix, faked."""

import asyncio
import dataclasses
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakeSecrets, heartbeat_ping
from lamplighter.adapters.heartbeat_ping import (
    PING_NAME,
    HeartbeatPing,
    has_ping_form,
)
from lamplighter.adapters.phoenix import PhoenixHealth, PhoenixViewer
from lamplighter.app.main import service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.core import Held
from lamplighter.ports import Failure, Secret
from tests.fake_clock import FakeClock
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import place_of, service_config

# Made up: the form of a check's URL, not a real check.
URL = "https://hc-ping.com/0b5c7d3e-made-up0-ping-urlforatest1"
OTHER_URL = "https://hc-ping.com/1c6d8e4f-made-up1-ping-urlforatest2"


def made_up(url: str = URL) -> Secret:
    return Secret(PING_NAME, url)


@pytest.mark.parametrize(
    "url",
    [URL, "https://hc-ping.com/made-up_key.0~9"],
)
def test_a_healthchecks_url_has_the_ping_form(url: str) -> None:
    assert has_ping_form(made_up(url))


@pytest.mark.parametrize(
    "url",
    [
        "http://hc-ping.com/made-up",
        "https://hc-ping.com/",
        "https://hc-ping.com.example/made-up",
        "https://hc-ping.com@example.com/made-up",
        "https://hc-ping.com/made-up?x=1",
        # A project's key and a check's slug: its secret is not its last part.
        "https://hc-ping.com/made-up-key/made-up-slug",
        "https://hc-ping.com/made-up#x",
        "https://hc-ping.com/made up",
        "https://hc-ping.com/made-up\n",
        "https://example.com/made-up",
    ],
)
def test_anything_else_does_not(url: str) -> None:
    assert not has_ping_form(made_up(url))


def pinged(
    answer: httpx.Response | Exception, call: str = "ping"
) -> tuple[Failure | None, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    ping = HeartbeatPing(Held(made_up()).get, httpx.MockTransport(handle))
    made = ping.ping() if call == "ping" else ping.ping_fail()
    return asyncio.run(made), seen


def test_a_ping_is_one_get_of_the_url_as_lamplighter() -> None:
    failed, seen = pinged(httpx.Response(200))
    assert failed is None
    [request] = seen
    assert (request.method, str(request.url)) == ("GET", URL)
    assert request.headers["User-Agent"] == "lamplighter"


def test_a_fail_ping_goes_to_the_fail_url() -> None:
    failed, seen = pinged(httpx.Response(200), call="fail")
    assert failed is None
    assert [str(request.url) for request in seen] == [f"{URL}/fail"]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(404), "The heartbeat ping was answered with status 404."),
        (
            httpx.Response(302, headers={"Location": URL}),
            "The heartbeat ping was answered with status 302.",
        ),
        (
            httpx.ConnectError(f"made up {URL}"),
            "The heartbeat ping did not get through.",
        ),
        (
            httpx.ReadTimeout(f"made up {URL}"),
            "The heartbeat ping did not get through.",
        ),
    ],
)
def test_a_ping_that_does_not_get_a_200_fails_with_no_part_of_the_url(
    answer: httpx.Response | Exception, message: str
) -> None:
    failed, seen = pinged(answer)
    assert isinstance(failed, Failure)
    assert (failed.kind, failed.message) == ("unavailable", message)
    assert "hc-ping" not in repr(failed)
    # A redirect is not followed.
    assert len(seen) == 1


def phoenix(
    answer: httpx.Response | Exception, setting: str = "http://127.0.0.1:6006"
) -> tuple[Failure | None, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return asyncio.run(PhoenixHealth(setting, http).health()), seen


def test_phoenix_is_up_when_its_address_answers_200() -> None:
    failed, seen = phoenix(httpx.Response(200))
    assert failed is None
    assert [str(request.url) for request in seen] == ["http://127.0.0.1:6006/"]


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(503),
        httpx.Response(404),
        httpx.Response(204),
        httpx.ConnectError("made up refusal"),
    ],
)
def test_phoenix_is_unavailable_on_any_other_answer(
    answer: httpx.Response | Exception,
) -> None:
    failed, _ = phoenix(answer)
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
    assert "made up" not in failed.message


def test_phoenix_too_slow_is_unavailable() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    http = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    health = PhoenixHealth("http://127.0.0.1:6006", http)
    failed = asyncio.run(health.health())
    assert isinstance(failed, Failure)
    assert failed.message == "Phoenix did not answer within 2 seconds."


def test_phoenix_off_this_mac_is_never_asked() -> None:
    failed, seen = phoenix(httpx.Response(200), setting="http://example.com:6006")
    assert isinstance(failed, Failure) and failed.kind == "fatal"
    assert seen == []


def test_the_service_asks_phoenix_only_at_an_address_on_this_mac(
    short_tmp: Path,
) -> None:
    config = service_config(short_tmp)
    built = service_parts(
        config,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    # The service gives the builder the address in force at each check.
    assert built.phoenix is not None
    assert isinstance(built.phoenix("http://127.0.0.1:6006"), PhoenixHealth)
    assert built.trace_viewer is not None
    assert isinstance(built.trace_viewer("http://127.0.0.1:6006"), PhoenixViewer)
    traces = dataclasses.replace(config.traces, phoenix_url="https://example.com")
    elsewhere = dataclasses.replace(config, traces=traces)
    built = service_parts(
        elsewhere,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    assert built.phoenix is None and built.trace_viewer is None


def test_a_ping_that_hangs_is_given_up_within_its_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hangs(request: httpx.Request) -> httpx.Response:
        del request
        await asyncio.sleep(5)
        return httpx.Response(200)

    monkeypatch.setattr(heartbeat_ping, "PING_TIMEOUT_S", 0.05)
    ping = HeartbeatPing(Held(made_up()).get, httpx.MockTransport(hangs))
    failed = asyncio.run(asyncio.wait_for(ping.ping(), 2.0))
    assert isinstance(failed, Failure)
    assert failed.message == "The heartbeat ping got no answer within 10 seconds."


def test_a_new_url_is_pinged_at_once_and_none_fails_with_no_get() -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200)

    url: Held[Secret | None] = Held(made_up())
    ping = HeartbeatPing(url.get, httpx.MockTransport(handle))
    assert asyncio.run(ping.ping()) is None
    url.put(made_up(OTHER_URL))
    assert asyncio.run(ping.ping()) is None
    url.put(None)
    failed = asyncio.run(ping.ping())
    assert failed is not None and failed.kind == "unavailable"
    assert asyncio.run(ping.ping_fail()) is not None
    assert seen == [URL, OTHER_URL]
