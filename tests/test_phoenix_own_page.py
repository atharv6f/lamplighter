"""The gate of the trace viewer: which names it answers, and what a page may load."""

import asyncio

import httpx
import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from scripts.phoenix.own_page_only import OwnPageOnly


async def _chats(_: Request) -> Response:
    return PlainTextResponse("a made-up chat")


VIEWER = Starlette(routes=[Route("/", _chats)], middleware=[Middleware(OwnPageOnly)])


def asked_as(host: str) -> httpx.Response:
    async def ask() -> httpx.Response:
        transport = httpx.ASGITransport(app=VIEWER)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:6006"
        ) as http:
            return await http.get("/", headers={"Host": host})

    return asyncio.run(ask())


@pytest.mark.parametrize("host", ["127.0.0.1:6006", "localhost:7007", "localhost"])
def test_a_request_to_this_mac_is_answered_with_the_page_limits(host: str) -> None:
    answer = asked_as(host)

    assert (answer.status_code, answer.text) == (200, "a made-up chat")
    limits = answer.headers["Content-Security-Policy"].split("; ")
    assert limits[0] == "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:"
    assert "frame-ancestors 'none'" in limits


@pytest.mark.parametrize(
    "host",
    [
        "site.example",
        "site.example:6006",
        "127.0.0.1.site.example:6006",
        "localhost.site.example",
        # A browser asks a name with these, though it breaks the rule for names.
        "a_name.site.example:6006",
        "bad name:6006",
        "",
    ],
)
def test_a_request_to_any_other_name_is_refused(host: str) -> None:
    answer = asked_as(host)

    assert answer.status_code == 403
    assert "chat" not in answer.text
