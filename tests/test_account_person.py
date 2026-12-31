"""Google, Slack and Notion are asked whose a saved sign-in is."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from lamplighter.adapters.account_person import (
    calendar_person,
    gmail_person,
    notion_person,
    slack_person,
)
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.app import main as main_module
from lamplighter.app.connector_file import MappingFile
from lamplighter.app.connector_offers import OFFERS, offered_file
from lamplighter.app.link.wire_connectors import ConnectorSources
from lamplighter.app.main import whose_account
from lamplighter.ports import Failure, HttpServer, OAuthSignIn, Secret, SignedInAs
from tests.test_connector_file import limits

TOKEN = Secret("t", "made-up-token")
type Asks = Callable[[httpx.AsyncClient, Secret], Awaitable[SignedInAs | Failure]]
SLACK = {
    "ok": True,
    "team": "Halyard",
    "team_id": "T100",
    "user": "jo",
    "user_id": "U200",
}


def asked(
    ask: Asks, answer: httpx.Response | Exception
) -> tuple[SignedInAs | Failure, httpx.Request]:
    """Ask with the service answering this, and give what came and the request."""
    got: list[httpx.Request] = []

    def service(request: httpx.Request) -> httpx.Response:
        got.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def go() -> SignedInAs | Failure:
        async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as http:
            return await ask(http, TOKEN)

    found = asyncio.run(go())
    [request] = got
    return found, request


@pytest.mark.parametrize(
    ("address", "company"),
    [
        ("jo.larkspur@gmail.com", False),
        ("Jo@GoogleMail.com", False),
        ("jo@halyard.example", True),
        ("jo@gmail.com.halyard.example", True),
    ],
)
def test_gmail_gives_the_address_and_no_key(address: str, company: bool) -> None:
    found, request = asked(
        gmail_person, httpx.Response(200, json={"emailAddress": address})
    )
    assert found == SignedInAs(None, address, company)
    assert request.url.host == "gmail.googleapis.com"
    assert request.url.path == "/gmail/v1/users/me/profile"
    assert request.headers["authorization"] == "Bearer made-up-token"


def test_a_calendar_is_its_accounts_address() -> None:
    said = {"id": "jo@halyard.example", "primary": True}
    found, request = asked(calendar_person, httpx.Response(200, json=said))
    assert found == SignedInAs(None, "jo@halyard.example", company=True)
    assert request.url.host == "www.googleapis.com"
    assert request.url.path == "/calendar/v3/users/me/calendarList/primary"


def test_slack_gives_the_key_a_new_sign_in_would() -> None:
    found, request = asked(slack_person, httpx.Response(200, json=SLACK))
    assert found == SignedInAs("T100/U200", "Halyard", company=True)
    assert str(request.url) == "https://slack.com/api/auth.test"


@pytest.mark.parametrize(
    ("ask", "answer"),
    [
        (gmail_person, httpx.Response(403, json={"emailAddress": "jo@a.example"})),
        (gmail_person, httpx.Response(200, json={"emailAddress": "Jo <jo@a.example>"})),
        (gmail_person, httpx.Response(200, json={})),
        (gmail_person, httpx.Response(200, text="no JSON")),
        (gmail_person, httpx.ConnectError("made-up-token")),
        (calendar_person, httpx.Response(200, json={"id": "jo@a.example"})),
        (calendar_person, httpx.Response(200, json={"id": "own", "primary": True})),
        (slack_person, httpx.Response(200, json={**SLACK, "ok": False})),
        (slack_person, httpx.Response(200, json={**SLACK, "user_id": ""})),
    ],
)
def test_an_answer_that_names_nobody_is_a_failure(
    ask: Asks, answer: httpx.Response | Exception
) -> None:
    found, _ = asked(ask, answer)
    assert isinstance(found, Failure)
    assert "made-up-token" not in found.message
    assert "example" not in found.message


class Session:
    """A session of Notion's server that gives one result."""

    def __init__(self, result: dict[str, Any] | SessionFailure) -> None:
        self.result = result
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float
    ) -> dict[str, Any] | SessionFailure:
        del timeout_s
        self.calls.append((name, arguments))
        return self.result


def notion(result: dict[str, Any] | SessionFailure) -> SignedInAs | Failure:
    session = Session(result)
    found = asyncio.run(notion_person(cast(McpSession, session)))
    assert session.calls == [("notion-get-self", {})]
    return found


def text(said: object) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(said)}]}


def test_notion_gives_the_key_a_new_sign_in_would() -> None:
    user = {"type": "person", "id": "u-2", "name": "Jo", "email": "jo@a.example"}
    space = {"id": "w-1", "name": "Larkspur"}
    found = notion(text({"workspace": space, "user": user}))
    assert found == SignedInAs("w-1/u-2", "Larkspur", company=False)
    unnamed = notion(text({"workspace": {"id": "w-1", "name": ""}, "user": user}))
    assert unnamed == SignedInAs("w-1/u-2", "w-1", company=False)


@pytest.mark.parametrize(
    "result",
    [
        {**text({"workspace": {"id": "w"}, "user": {"id": "u"}}), "isError": True},
        text({"workspace": {"id": "w"}}),
        text(["w", "u"]),
        {"content": [{"type": "text", "text": "Jo"}]},
        {"content": []},
        SessionFailure("bad_reply", "made up"),
    ],
)
def test_a_notion_answer_that_names_nobody_is_a_failure(
    result: dict[str, Any] | SessionFailure,
) -> None:
    assert isinstance(notion(result), Failure)


def test_each_sign_in_is_shown_only_to_the_company_that_gave_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[tuple[str, str]] = []

    def service(request: httpx.Request) -> httpx.Response:
        token = request.headers.get("authorization", "")
        shown.append((request.url.host, token.removeprefix("Bearer ")))
        return httpx.Response(503)

    real = httpx.AsyncClient

    def made_up(**options: Any) -> httpx.AsyncClient:
        assert options["trust_env"] is False
        return real(
            transport=httpx.MockTransport(service), headers=options.get("headers")
        )

    monkeypatch.setattr(main_module.httpx, "AsyncClient", made_up)
    linked: list[str] = []

    def link_for(server: str, *others: object) -> object:
        del others
        linked.append(server)
        raise ConnectionError

    sources = ConnectorSources(cast(Any, None), cast(Any, link_for), limits(tmp_path))
    ask = whose_account(sources)

    def asks(mapping: MappingFile) -> list[tuple[str, str]]:
        shown.clear()

        async def asked() -> SignedInAs | Failure | None:
            return await ask(mapping, TOKEN)

        found = asyncio.run(asked())
        assert found is None or isinstance(found, Failure)
        return list(shown)

    shipped = {each.service: offered_file(each, limits(tmp_path)) for each in OFFERS}
    token = "made-up-token"
    assert asks(shipped["gmail"]) == [("gmail.googleapis.com", token)]
    assert asks(shipped["calendar"]) == [("www.googleapis.com", token)]
    assert asks(shipped["slack"]) == [("slack.com", token)]
    assert asks(shipped["github"]) == [("api.github.com", token)]
    with pytest.raises(ConnectionError):
        asks(shipped["notion"])
    assert linked == ["notion"]
    # A file that names another server, or another sign-in, is asked nothing.
    for name in ("gmail", "calendar", "slack", "notion", "github"):
        elsewhere = HttpServer("http", "https://mcp.example.invalid/mcp")
        assert asks(replace(shipped[name], transport=elsewhere)) == []
        sign_in = shipped[name].sign_in
        if isinstance(sign_in, OAuthSignIn):
            other = replace(sign_in, issuer="https://sign-in.example.invalid")
            assert asks(replace(shipped[name], sign_in=other)) == []
    assert linked == ["notion"]
