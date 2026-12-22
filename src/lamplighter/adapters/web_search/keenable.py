"""Searches the web with Keenable's hosted search, which needs no account."""

from typing import Any, cast

import httpx

from lamplighter.adapters.mcp_wire import parsed
from lamplighter.adapters.web_search.hosted import (
    SECONDS,
    Service,
    ask,
    field_of,
    hits_from,
    safe_hit,
)
from lamplighter.ports import Failure, WebHit, WebHits

URL = "https://api.keenable.ai/mcp"
# The most the service is asked to send of one page. The tool cuts at about
# this length too, so more would only be thrown away.
_MOST_SNIPPET_CHARS = 2_000


class KeenableSearch:
    """Searches with Keenable, up to its free limit. Satisfies WebSearch."""

    def __init__(
        self,
        client_version: str,
        network: httpx.AsyncBaseTransport | None = None,
        seconds: float = SECONDS,
    ) -> None:
        """Name this program's version to the service. `network` is a test's own."""
        self._service = Service("Keenable", URL, client_version, network, seconds)

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Give up to `most` pages."""
        got = await ask(
            self._service,
            "search_web_pages",
            {
                "query": query,
                "max_results": most,
                "snippet_max_length": _MOST_SNIPPET_CHARS,
                # Its plain form puts a line of dashes between results, and a
                # page's own text may hold such a line.
                "output_format": "json",
            },
        )
        if isinstance(got, Failure):
            return got
        listed = field_of(_answer(got), "results")
        return hits_from(self._service, listed, _hit, most)


def _answer(result: dict[str, Any]) -> object:
    # The JSON comes as the text of the result's one block. `parsed` refuses
    # what could not be saved later, such as half of a character pair.
    blocks = result.get("content")
    if not isinstance(blocks, list) or not blocks:
        return None
    text = field_of(cast(list[object], blocks)[0], "text")
    try:
        return parsed(text) if isinstance(text, str) else None
    except (ValueError, RecursionError):
        return None


def _hit(found: object) -> WebHit | None:
    snippet = field_of(found, "snippet")
    return safe_hit(
        field_of(found, "url"),
        field_of(found, "title"),
        snippet if isinstance(snippet, str) else "",
        field_of(found, "published_at"),
    )
