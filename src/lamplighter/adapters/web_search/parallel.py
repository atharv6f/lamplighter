"""Searches the web with Parallel's hosted search, which needs no account."""

from typing import cast

import httpx

from lamplighter.adapters.web_search.hosted import (
    SECONDS,
    Service,
    ask,
    field_of,
    hits_from,
    safe_hit,
)
from lamplighter.ports import Failure, WebHit, WebHits

URL = "https://mcp.parallel.ai/mcp"


class ParallelSearch:
    """Searches with Parallel, up to its free limit. Satisfies WebSearch."""

    def __init__(
        self,
        client_version: str,
        network: httpx.AsyncBaseTransport | None = None,
        seconds: float = SECONDS,
    ) -> None:
        """Name this program's version to the service. `network` is a test's own."""
        self._service = Service("Parallel", URL, client_version, network, seconds)

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Give up to `most` pages. The service picks how many it sends."""
        got = await ask(
            self._service,
            "web_search",
            {"objective": query, "search_queries": [query]},
        )
        if isinstance(got, Failure):
            return got
        found = got.get("structuredContent")
        return hits_from(self._service, field_of(found, "results"), _hit, most)


def _hit(found: object) -> WebHit | None:
    excerpts = field_of(found, "excerpts")
    parts = cast(list[object], excerpts) if isinstance(excerpts, list) else []
    text = "\n\n".join(part for part in parts if isinstance(part, str))
    return safe_hit(
        field_of(found, "url"),
        field_of(found, "title"),
        text,
        field_of(found, "publish_date"),
    )
