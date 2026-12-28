"""Makes one request at a time to the Phoenix on this Mac, within a time limit."""

import asyncio
from collections.abc import Awaitable

import httpx

from lamplighter.adapters.phoenix.graphql import answered, holds_errors
from lamplighter.ports import Failure, FailureEffect, FailureKind, JsonObject

_SOURCE = "TraceSink/phoenix"
_PROTOBUF = {"Content-Type": "application/x-protobuf"}
# Phoenix's answers that say "busy or not there right now". It answers 503
# when its queue is full.
_TRY_AGAIN = frozenset({429, 502, 503, 504})


class PhoenixCalls:
    """The three kinds of request a sink makes: send spans, ask, and delete.

    `address` is one that `local_address` gave. None of them follows a
    redirect, so nothing reaches another address.
    """

    def __init__(self, address: str, http: httpx.AsyncClient, limit_s: float) -> None:
        self._address = address
        self._http = http
        self._limit_s = limit_s

    async def send(self, body: bytes) -> Failure | None:
        """Hand Phoenix one OTLP trace request."""
        answer = await self._request(
            self._http.post(
                f"{self._address}/v1/traces",
                content=body,
                headers=_PROTOBUF,
                timeout=None,
                follow_redirects=False,
            )
        )
        if isinstance(answer, Failure):
            return answer
        return None if answer.status_code == 200 else _refused(answer.status_code)

    async def post_question(self, asked: JsonObject) -> httpx.Response | Failure:
        """Ask one GraphQL question and give the answer as it came."""
        return await self._request(
            self._http.post(
                f"{self._address}/graphql",
                json=asked,
                timeout=None,
                follow_redirects=False,
            )
        )

    async def ask(self, asked: JsonObject) -> dict[str, object] | Failure:
        """Ask one GraphQL question and give the answer's fields by name."""
        answer = await self.post_question(asked)
        if isinstance(answer, Failure):
            return answer
        if answer.status_code != 200:
            message = f"The trace store answered {answer.status_code}."
            return failure("unavailable", "unknown", message)
        fields = answered(answer.content)
        if fields is None:
            return unreadable()
        if holds_errors(answer.content):
            # What it could not look up reads as nothing held, which is wrong.
            message = "The trace store could not look for what it holds."
            return failure("unavailable", "unknown", message)
        return fields

    async def delete(self, path: str) -> Failure | None:
        """Have Phoenix delete what is at `path`. One that is not there is deleted."""
        answer = await self._request(
            self._http.delete(
                f"{self._address}/v1/{path}", timeout=None, follow_redirects=False
            )
        )
        if isinstance(answer, Failure):
            return answer
        if answer.status_code in (204, 404):
            return None
        return _refused(answer.status_code)

    async def _request(
        self, call: Awaitable[httpx.Response]
    ) -> httpx.Response | Failure:
        # The library's own limits are per read, so one limit for the whole
        # request is waited here instead.
        try:
            return await asyncio.wait_for(call, self._limit_s)
        except TimeoutError:
            return failure(
                "timeout", "unknown", "The trace store did not answer in time."
            )
        except httpx.RequestError:
            return failure(
                "unavailable",
                "unknown",
                f"The trace store cannot be reached at {self._address}.",
            )


def failure(kind: FailureKind, effect: FailureEffect, message: str) -> Failure:
    """Give a failure of the sink."""
    return Failure(kind=kind, effect=effect, message=message, source=_SOURCE)


def unreadable() -> Failure:
    """Give the failure for an answer that is not in the shape asked for."""
    return failure("fatal", "unknown", "The trace store's answer cannot be read.")


def _refused(status: int) -> Failure:
    """Give what an answer that did not do as asked means to the caller."""
    message = f"The trace store answered {status}."
    if status in _TRY_AGAIN:
        return failure("unavailable", "unknown", message)
    if 400 <= status <= 499:
        return failure("invalid_input", "none", message)
    return failure("fatal", "unknown", message)
