"""Asks the Phoenix on this Mac what it shows of a span."""

import asyncio
import re

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.phoenix.graphql import answered, field, holds_errors
from lamplighter.ports import Failure, FailureKind

ANSWER_S = 2.0
_SOURCE = "TraceViewer/phoenix"
_ASKED = "s0"
# An id Phoenix gives its projects and sessions. It goes into an address the
# app opens, so nothing else is let through.
_ID = re.compile(r"[A-Za-z0-9_=-]{1,200}")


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
        found = await self._span(span_id, "spanId")
        return found if isinstance(found, Failure) else found is not None

    async def chat_page(self, span_id: str) -> str | None | Failure:
        """Give the path of the page of the session that Phoenix filed the span in."""
        # Phoenix's own redirect to a session goes by its name, which may hold
        # any character. Its own ids for the page need no escape.
        wanted = "project { id } trace { session { id } }"
        found = await self._span(span_id, wanted)
        if found is None or isinstance(found, Failure):
            return found
        project = field(field(found, "project"), "id")
        session = field(field(field(found, "trace"), "session"), "id")
        if not (_is_id(project) and _is_id(session)):
            return _failure("fatal", "Phoenix's answer cannot be read.")
        return f"/projects/{project}/sessions/{session}"

    async def _span(self, span_id: str, wanted: str) -> object:
        """Give what Phoenix says of the span, None for one it has not, or a Failure."""
        if self._address is None:
            return _failure("fatal", "Phoenix's address is not on this Mac.")
        # A span id is 16 hex characters, so it needs no escape.
        asked = f'getSpanByOtelId(spanId: "{span_id}") {{ {wanted} }}'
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
        return found[_ASKED]


def _is_id(value: object) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
