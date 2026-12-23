"""GitHub is asked when a token ends, and a call that fails gives no day."""

import asyncio
from datetime import date
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters.github_token_end import github_token_end
from lamplighter.app import main as main_module
from lamplighter.app.connector_offers import OFFERS, offered_file
from lamplighter.app.main import token_end
from lamplighter.ports import HttpServer, Secret, StdioServer
from tests.broker_world import LOCAL
from tests.test_connector_file import limits

TOKEN = Secret("t", "made-up-token")
ENDS = "github-authentication-token-expiration"


def asked(answer: httpx.Response | Exception) -> tuple[date | None, httpx.Request]:
    """Ask with GitHub answering this, and give the day and the request it got."""
    got: list[httpx.Request] = []

    def github(request: httpx.Request) -> httpx.Response:
        got.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    day = asyncio.run(github_token_end(TOKEN, httpx.MockTransport(github)))
    [request] = got
    return day, request


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("2027-03-23 08:15:00 UTC", date(2027, 3, 23)),
        ("2027-03-23 23:30:00 -0800", date(2027, 3, 24)),
        ("2027-03-23 01:30:00 +0200", date(2027, 3, 22)),
        ("in ninety days", None),
    ],
)
def test_the_day_is_the_one_in_utc(text: str, day: date | None) -> None:
    found, request = asked(httpx.Response(200, headers={ENDS: text}, json=[]))
    assert found == day
    assert request.url.host == "api.github.com" and request.url.scheme == "https"
    assert request.headers["authorization"] == "Bearer made-up-token"


def test_a_token_with_no_end_has_no_day() -> None:
    assert asked(httpx.Response(200, json=[]))[0] is None


def test_a_github_out_of_reach_gives_no_day() -> None:
    assert asked(httpx.ConnectError("made up"))[0] is None


def test_only_a_token_for_github_s_own_server_is_shown_to_github(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []

    async def noted(token: Secret) -> date:
        shown.append(token.reveal())
        return date(2027, 3, 23)

    monkeypatch.setattr(main_module, "github_token_end", noted)
    elsewhere = HttpServer("http", "https://mcp.example.invalid/mcp")
    others: list[HttpServer | StdioServer] = [elsewhere, LOCAL]
    for transport in others:
        assert asyncio.run(token_end(transport, TOKEN)) is None
    assert shown == []
    [github] = [offer for offer in OFFERS if offer.server == "github"]
    shipped = offered_file(github, limits(tmp_path)).transport
    assert asyncio.run(token_end(shipped, TOKEN)) == date(2027, 3, 23)
