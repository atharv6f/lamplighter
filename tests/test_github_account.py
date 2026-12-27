"""GitHub is asked whose token it is and when it ends."""

import asyncio
from datetime import date
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters.github_account import TokenOwner, github_token_owner
from lamplighter.app import main as main_module
from lamplighter.app.connector_offers import OFFERS, offered_file
from lamplighter.app.main import token_owner
from lamplighter.ports import Failure, HttpServer, Secret, SignedInAs, StdioServer
from tests.broker_world import LOCAL
from tests.test_connector_file import limits

TOKEN = Secret("t", "made-up-token")
ENDS = "github-authentication-token-expiration"
JO = {"id": 4242, "login": "jo-made-up", "type": "User"}
WHO = SignedInAs("4242", "jo-made-up", company=False)


def asked(
    answer: httpx.Response | Exception,
) -> tuple[TokenOwner | Failure, httpx.Request]:
    """Ask with GitHub answering this, and give what came and the request it got."""
    got: list[httpx.Request] = []

    def github(request: httpx.Request) -> httpx.Response:
        got.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    owner = asyncio.run(github_token_owner(TOKEN, httpx.MockTransport(github)))
    [request] = got
    return owner, request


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
    found, request = asked(httpx.Response(200, headers={ENDS: text}, json=JO))
    assert found == TokenOwner(WHO, day)
    assert str(request.url) == "https://api.github.com/user"
    assert request.headers["authorization"] == "Bearer made-up-token"


def test_a_token_with_no_end_has_no_day() -> None:
    assert asked(httpx.Response(200, json=JO))[0] == TokenOwner(WHO, None)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.ConnectError("made up"),
        httpx.Response(401, json={"message": "Bad credentials"}),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=["a list"]),
        httpx.Response(200, json={"login": "jo-made-up"}),
        httpx.Response(200, json={"id": True, "login": "jo-made-up"}),
        httpx.Response(200, json={"id": 4242, "login": ""}),
    ],
)
def test_an_answer_that_names_nobody_is_a_failure(
    answer: httpx.Response | Exception,
) -> None:
    found, _ = asked(answer)
    assert isinstance(found, Failure)
    assert "made-up-token" not in found.message


def test_only_a_token_for_github_s_own_server_is_shown_to_github(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []

    async def noted(token: Secret) -> TokenOwner:
        shown.append(token.reveal())
        return TokenOwner(WHO, None)

    monkeypatch.setattr(main_module, "github_token_owner", noted)
    elsewhere = HttpServer("http", "https://mcp.example.invalid/mcp")
    others: list[HttpServer | StdioServer] = [elsewhere, LOCAL]
    for transport in others:
        assert asyncio.run(token_owner(transport, TOKEN)) is None
    assert shown == []
    [github] = [offer for offer in OFFERS if offer.service == "github"]
    shipped = offered_file(github, limits(tmp_path)).transport
    assert asyncio.run(token_owner(shipped, TOKEN)) == TokenOwner(WHO, None)
