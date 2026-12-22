"""Asks the Phoenix on this Mac whether it holds a span."""

import asyncio

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.phoenix.graphql import answered, holds_errors
from lamplighter.ports import Failure, FailureKind

ANSWER_S = 2.0
_SOURCE = "TraceViewer/phoenix"
_ASKED = "s0"


class PhoenixViewer:
    """The trace store Phoenix, asked for one span by its id. Satisfies TraceViewer.

    Phoenix's own redirect to a span asks the same question, in every
    project, so a span held here is one whose page opens. An address that
    is not exactly `http://127.0.0.1:` and a port is never asked. The
    client must take no proxy from the environment and follow no redirect.
    """

    def __init__(self, setting: str, http: httpx.AsyncClient) -> None:
        """Ask the Phoenix at the address the setting names."""
        self._address = local_address(setting)
        self._http = http

    async def holds(self, span_id: str) -> bool | Failure:
        """Say whether Phoenix holds the span now."""
        if self._address is None:
            return _failure("fatal", "Phoenix's address is not on this Mac.")
        # A span id is 16 hex characters, so it needs no escape.
        asked = f'getSpanByOtelId(spanId: "{span_id}") {{ spanId }}'
        question = f"{{ {_ASKED}: {asked} }}"
        try:
            answer = await asyncio.wait_for(
                self._http.post(f"{self._address}/graphql", json={"query": question}),
                ANSWER_S,
            )
        except TimeoutError:
            return _failure("timeout", "Phoenix did not answer within 2 seconds.")
        except httpx.ConnectError:
            return _failure("unavailable", "Nothing listens at Phoenix's address.")
        except httpx.HTTPError:
            # The library's own text stays out: it may hold the request.
            return _failure("transient", "Phoenix did not answer.")
        if answer.status_code != 200:
            return _failure(
                "transient", f"Phoenix answered with status {answer.status_code}."
            )
        found = answered(answer.content)
        if found is None or _ASKED not in found:
            return _failure("fatal", "Phoenix's answer cannot be read.")
        if holds_errors(answer.content):
            return _failure("transient", "Phoenix could not look for it.")
        # A span it does not hold is null.
        return found[_ASKED] is not None


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
