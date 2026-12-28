"""Sends spans to a Phoenix on this Mac, then asks until Phoenix shows it holds them.

Phoenix answers the send before it has stored anything, so a 200 alone
says nothing. The sink asks for the batch's span ids until each is found,
and only then says the batch is stored.
"""

import asyncio
import itertools
from collections.abc import Sequence

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.phoenix.calls import PhoenixCalls, failure, unreadable
from lamplighter.adapters.phoenix.filing import filing_of
from lamplighter.adapters.phoenix.free_model import (
    add_free,
    free_model_names,
    names_listed,
    was_added,
    which_are_listed,
)
from lamplighter.adapters.phoenix.graphql import field
from lamplighter.adapters.phoenix.held_sessions import HeldSessions
from lamplighter.adapters.phoenix.otlp import encoded
from lamplighter.ports import Clock, Failure, Span, TracePlace

REQUEST_LIMIT_S = 10.0
CONFIRM_LIMIT_S = 30.0
# The waits between two rounds of questions, in seconds. The last repeats.
_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.0)
# Phoenix reads its price list again every 5 seconds. A call it stores before
# that is never priced, and so never in the charts of the most used models.
PRICES_READ_WITHIN_S = 6.0
# Phoenix refuses a question that names more than 50 things.
_IDS_PER_QUESTION = 50
_NOT_HERE = failure(
    "denied",
    "none",
    "The trace store's address is not on this Mac. Nothing was sent.",
)


class PhoenixSink:
    """A trace store that is a Phoenix on this Mac. Satisfies TraceSink.

    A chat's folder is a project there and the chat is a session, so its
    page shows each turn of it. With a `project`, all chats go to that one.

    An address that is not exactly `http://127.0.0.1:` and a port is never
    sent to: every call then answers `denied`. The client must take no
    proxy from the environment and follow no redirect.
    """

    def __init__(
        self,
        setting: str,
        project: str | None,
        http: httpx.AsyncClient,
        clock: Clock,
        request_limit_s: float = REQUEST_LIMIT_S,
    ) -> None:
        address = local_address(setting)
        self._calls = (
            None if address is None else PhoenixCalls(address, http, request_limit_s)
        )
        self._project = project
        self._clock = clock
        # The models on this Mac that this sink knows Phoenix has listed.
        self._listed: set[str] = set()

    @property
    def leaves_this_mac(self) -> bool:
        """Whether the setting was anything but the one address on this Mac."""
        return self._calls is None

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        """Send the batch, then ask until Phoenix shows every span of it."""
        if not spans:
            return None
        if self._calls is None:
            return _NOT_HERE
        unreached = await self._list_free_models(self._calls, spans)
        if unreached is not None:
            return unreached
        body = encoded(spans, filing_of(place, self._project))
        sent = await self._calls.send(body)
        if sent is not None:
            return sent
        ids = list(dict.fromkeys(span.span_id for span in spans))
        return await self._confirm(self._calls, ids)

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        """Have Phoenix delete the chat's sessions of another name or project."""
        if self._calls is None:
            return _NOT_HERE
        filing = filing_of(place, self._project)
        return await HeldSessions(self._calls).clear_all_but(filing, trace_ids)

    async def forget(self, chat_id: str) -> Failure | None:
        """Have Phoenix delete the chat's sessions, which takes their traces too."""
        if self._calls is None:
            return _NOT_HERE
        return await HeldSessions(self._calls).forget(chat_id, self._project)

    async def _list_free_models(
        self, calls: PhoenixCalls, spans: Sequence[Span]
    ) -> Failure | None:
        """Have Phoenix list each model on this Mac that the batch has a call of.

        It gives a failure only when Phoenix is not reached. A Phoenix that
        refuses a model still gets the spans: they matter more than a chart,
        and the next batch tries again.
        """
        wanted = [n for n in free_model_names(spans) if n not in self._listed]
        if not wanted:
            return None
        answer = await calls.post_question(which_are_listed())
        if isinstance(answer, Failure):
            return answer
        listed = names_listed(answer.content)
        if listed is None:
            return None
        self._listed |= listed
        taken = False
        for name in wanted:
            if name in listed:
                continue
            added = await calls.post_question(add_free(name))
            if isinstance(added, Failure):
                return added
            taken = was_added(added.content) or taken
        if taken:
            await asyncio.sleep(PRICES_READ_WITHIN_S)
        return None

    async def _confirm(self, calls: PhoenixCalls, ids: list[str]) -> Failure | None:
        """Ask for the ids until none is missing or the time to confirm is over."""
        started = self._clock.monotonic()
        missing = ids
        # Each round waits, so the time to confirm runs out and ends the loop.
        for wait in itertools.chain(_WAITS, itertools.repeat(_WAITS[-1])):
            found: set[str] = set()
            for start in range(0, len(missing), _IDS_PER_QUESTION):
                if self._clock.monotonic() - started >= CONFIRM_LIMIT_S:
                    return _not_confirmed(len(missing) - len(found))
                chunk = missing[start : start + _IDS_PER_QUESTION]
                answer = await self._ask(calls, chunk)
                if isinstance(answer, Failure):
                    return answer
                found |= answer
            missing = [span_id for span_id in missing if span_id not in found]
            if not missing:
                return None
            await self._clock.sleep(wait)
        raise AssertionError("the waits never end")

    async def _ask(self, calls: PhoenixCalls, ids: Sequence[str]) -> set[str] | Failure:
        """Give the ids of the question that Phoenix holds, in any project."""
        # Phoenix's plain list of spans gives each span whole, with every text
        # just sent to it. This question gives the ids and nothing else.
        fields = await calls.ask({"query": _question(ids)})
        return fields if isinstance(fields, Failure) else _ids_in(fields)


def _not_confirmed(count: int) -> Failure:
    return failure(
        "timeout",
        "unknown",
        f"The trace store took the batch but does not show {count} of its"
        " spans. If the trace store was just started again, this passes by"
        " itself.",
    )


def _question(ids: Sequence[str]) -> str:
    # An id is 16 hex characters, so it needs no escape.
    asked = " ".join(
        f's{place}: getSpanByOtelId(spanId: "{span_id}") {{ spanId }}'
        for place, span_id in enumerate(ids)
    )
    return f"{{ {asked} }}"


def _ids_in(fields: dict[str, object]) -> set[str] | Failure:
    """Give the id of each span held, or a failure for no such answer."""
    found: set[str] = set()
    for span in fields.values():
        # A span it does not hold is null.
        if span is None:
            continue
        span_id = field(span, "spanId")
        if not isinstance(span_id, str):
            return unreadable()
        found.add(span_id)
    return found
