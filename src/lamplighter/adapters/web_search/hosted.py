"""What the search services share: a call to a hosted MCP server, and a safe hit.

Each service gives its search as a tool of an MCP server on its own site,
which answers with no account up to a limit of its own.
"""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import httpx

from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Failure, FailureKind, JsonObject, WebHit, WebHits

# How long one service may take, its handshake included. It is a little less
# than half of what the port promises, so a second service still has its turn
# when the first never answers.
SECONDS = 12.0
# A longer address is one web_fetch would refuse, and a longer title tells
# nothing more.
_MOST_URL_CHARS = 2_048
_MOST_TITLE_CHARS = 200

_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_KINDS: dict[str, FailureKind] = {"throttled": "throttled", "timed_out": "timeout"}


@dataclass(frozen=True, slots=True)
class Service:
    """Where one service listens, and how this program reaches it.

    `name` is the service's name as you are shown it. `network` replaces the
    real network in a test.
    """

    name: str
    url: str
    client_version: str
    network: httpx.AsyncBaseTransport | None = None
    seconds: float = SECONDS


async def ask(
    service: Service, tool: str, arguments: JsonObject
) -> dict[str, Any] | Failure:
    """Call one tool of the service in a session of its own, and give its result.

    A new session each time costs one short round trip with a server that
    speaks today's MCP, and leaves nothing open between searches: nothing to
    lose, to share or to close at the end.
    """
    session = McpSession(
        HttpTransport(service.url, service.network),
        service.name,
        service.client_version,
    )
    try:
        async with asyncio.timeout(service.seconds):
            refused = await session.open()
            got = refused or await session.call_tool(
                tool, dict(arguments), service.seconds
            )
    except TimeoutError:
        got = SessionFailure("timed_out", "The server did not answer in time.")
    finally:
        await session.close()
    if isinstance(got, SessionFailure):
        return _failure(service, got)
    if got.get("isError") is True:
        # A service also says "wait" this way, but in words of its own, which
        # are never passed on.
        return _unusable(service, "refused the search")
    return got


def hits_from(
    service: Service,
    listed: object,
    hit_of: Callable[[object], WebHit | None],
    most: int,
) -> WebHits | Failure:
    """Make the answer from the results a service listed, each read by `hit_of`.

    Anything but a list is an answer in a shape this code does not know. That
    is a failure, so it is never taken for a search that found nothing.
    """
    if not isinstance(listed, list):
        return _unusable(service, "gave no usable answer")
    kept: dict[tuple[str, str], WebHit] = {}
    for each in cast(list[object], listed):
        hit = hit_of(each)
        if hit is not None:
            kept.setdefault(_page_of(hit), hit)
    return WebHits(service.name, tuple(kept.values())[:most])


def _page_of(hit: WebHit) -> tuple[str, str]:
    # A service may list one page twice, as http and https or with a mark of
    # where its reader came from after the "?". Two pages that differ only
    # there, as a shop's do, have titles of their own.
    front = hit.url.partition("?")[0].partition("#")[0]
    place = front.partition("://")[2].removeprefix("www.").rstrip("/")
    return place, hit.title


def _unusable(service: Service, what: str) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"{service.name} {what}.",
        source=_source(service),
    )


def _failure(service: Service, failure: SessionFailure) -> Failure:
    said = {
        "throttled": "asked to wait before the next search",
        "timed_out": "did not answer in time",
        "unreachable": "could not be reached",
    }
    kind = _KINDS.get(failure.kind, "unavailable")
    wait = failure.retry_after_s if kind == "throttled" else None
    return Failure(
        kind=kind,
        effect="none",
        message=f"{service.name} {said.get(failure.kind, 'gave no usable answer')}.",
        source=_source(service),
        retry_after_ms=None if wait is None else wait * 1000,
        detail={"session": failure.kind, "said": failure.detail},
    )


def _source(service: Service) -> str:
    return f"WebSearch/{service.name.lower()}"


def field_of(value: object, name: str) -> object:
    """Give a field of a service's answer, or None when there is no such field."""
    return cast(dict[str, Any], value).get(name) if isinstance(value, dict) else None


def safe_hit(url: object, title: object, text: str, published: object) -> WebHit | None:
    """Make a hit of a service's fields, or None when its address is not a web page's.

    A title may hold line breaks, and a page's author wrote it, so it is
    made one line here: a reader then knows that a new line starts a new part.
    """
    if not isinstance(url, str) or len(url.split()) != 1:
        return None
    url = url.strip()
    if len(url) > _MOST_URL_CHARS:
        return None
    if not url.lower().startswith(("http://", "https://")):
        return None
    line = " ".join(title.split()) if isinstance(title, str) else ""
    day = _DAY.match(published) if isinstance(published, str) else None
    return WebHit(
        url, line[:_MOST_TITLE_CHARS] or url, text, day.group() if day else None
    )
