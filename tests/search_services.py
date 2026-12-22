"""Made-up search services: MCP servers on httpx's mock, in each service's own shape."""

import asyncio
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from lamplighter.adapters.mcp_wire import MODERN
from lamplighter.ports import WebHit


@dataclass
class MadeUpService:
    """A server that answers each search with `result`, and notes what it was sent.

    `refuse` answers every call of a tool in place of the result, and
    `silent` names a method the server never answers.
    """

    result: dict[str, Any]
    refuse: Callable[[], httpx.Response] | None = None
    silent: str = ""
    sent: list[httpx.Request] = field(default_factory=list[httpx.Request])
    calls: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])

    @property
    def network(self) -> httpx.AsyncBaseTransport:
        return httpx.MockTransport(self._answer)

    async def _answer(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        body = json.loads(request.content)
        if body["method"] == self.silent:
            await asyncio.Event().wait()
        if body["method"] == "server/discover":
            return _replied(body, {"supportedVersions": [MODERN], "capabilities": {}})
        assert body["method"] == "tools/call", body
        self.calls.append(body["params"])
        if self.refuse is not None:
            return self.refuse()
        return _replied(body, self.result)


def _replied(body: dict[str, Any], result: dict[str, Any]) -> httpx.Response:
    message = {"jsonrpc": "2.0", "id": body["id"], "result": result}
    # Both services answer as a stream of events.
    data = f"event: message\ndata: {json.dumps(message)}\n\n"
    return httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=data.encode()
    )


def parallel_result(hits: Sequence[WebHit]) -> dict[str, Any]:
    """The hits as Parallel gives them: structured, and once more as text."""
    found = {
        "search_id": "search_made_up",
        "results": [
            {
                "url": hit.url,
                "title": hit.title,
                "publish_date": hit.published,
                "excerpts": [hit.text],
            }
            for hit in hits
        ],
        "warnings": None,
    }
    text = {"type": "text", "text": json.dumps(found)}
    return {"content": [text], "structuredContent": found, "isError": False}


def keenable_result(hits: Sequence[WebHit]) -> dict[str, Any]:
    """The hits as Keenable gives them: JSON inside a text, with no unknown date."""
    listed: list[dict[str, Any]] = []
    for hit in hits:
        one = {"url": hit.url, "title": hit.title, "snippet": hit.text}
        if hit.published is not None:
            one["published_at"] = f"{hit.published}T01:29:49Z"
        listed.append(one)
    found = {"id": "srh_made_up", "query": "made up", "results": listed}
    return {"content": [{"type": "text", "text": json.dumps(found)}]}
