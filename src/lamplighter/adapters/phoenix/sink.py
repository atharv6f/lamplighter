"""Sends spans to a Phoenix on this Mac, then asks until Phoenix shows it holds them.

Phoenix answers the send before it has stored anything, so a 200 alone
says nothing. The sink asks for the batch's span ids until each is found,
and only then says the batch is stored.
"""

import asyncio
import itertools
from collections.abc import Awaitable, Sequence

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.phoenix.free_model import (
    add_free,
    free_model_names,
    names_listed,
    was_added,
    which_are_listed,
)
from lamplighter.adapters.phoenix.graphql import answered, field
from lamplighter.adapters.phoenix.otlp import encoded
from lamplighter.ports import (
    Clock,
    Failure,
    FailureEffect,
    FailureKind,
    JsonObject,
    Span,
)

_SOURCE = "TraceSink/phoenix"
_HEADERS = {"Content-Type": "application/x-protobuf"}
# Phoenix's answers that say "busy or not there right now". It answers 503
# when its queue is full.
_TRY_AGAIN = frozenset({429, 502, 503, 504})
REQUEST_LIMIT_S = 10.0
CONFIRM_LIMIT_S = 30.0
# The waits between two rounds of questions, in seconds. The last repeats.
_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.0)
# Phoenix reads its price list again every 5 seconds. A call it stores before
# that is never priced, and so never in the charts of the most used models.
PRICES_READ_WITHIN_S = 6.0
# Phoenix refuses a question that names more than 50 things.
_IDS_PER_QUESTION = 50
_NOT_HERE = Failure(
    kind="denied",
    effect="none",
    message="The trace store's address is not on this Mac. Nothing was sent.",
    source=_SOURCE,
)


class PhoenixSink:
    """A trace store that is a Phoenix on this Mac. Satisfies TraceSink.

    An address that is not exactly `http://127.0.0.1:` and a port is never
    sent to: every call then answers `denied`. The client must take no
    proxy from the environment and follow no redirect.
    """

    def __init__(
        self,
        setting: str,
        project: str,
        http: httpx.AsyncClient,
        clock: Clock,
        request_limit_s: float = REQUEST_LIMIT_S,
    ) -> None:
        self._address = local_address(setting)
        self._project = project
        self._http = http
        self._clock = clock
        self._request_limit_s = request_limit_s
        # The models on this Mac that this sink knows Phoenix has listed.
        self._listed: set[str] = set()

    @property
    def leaves_this_mac(self) -> bool:
        """Whether the setting was anything but the one address on this Mac."""
        return self._address is None

    async def export(self, spans: Sequence[Span]) -> Failure | None:
        """Send the batch, then ask until Phoenix shows every span of it."""
        if not spans:
            return None
        if self._address is None:
            return _NOT_HERE
        unreached = await self._list_free_models(self._address, spans)
        if unreached is not None:
            return unreached
        sent = await self._send(self._address, encoded(spans, self._project))
        if sent is not None:
            return sent
        ids = list(dict.fromkeys(span.span_id for span in spans))
        return await self._confirm(self._address, ids)

    async def forget(self, session_id: str) -> Failure | None:
        """Have Phoenix delete the session, which takes its traces with it."""
        if self._address is None:
            return _NOT_HERE
        answer = await self._request(
            self._address,
            self._http.delete(
                f"{self._address}/v1/sessions/{session_id}",
                timeout=None,
                follow_redirects=False,
            ),
        )
        if isinstance(answer, Failure):
            return answer
        # Phoenix answers 404 when it holds no span of the session.
        if answer.status_code in (204, 404):
            return None
        return _refused(answer.status_code)

    async def _list_free_models(
        self, address: str, spans: Sequence[Span]
    ) -> Failure | None:
        """Have Phoenix list each model on this Mac that the batch has a call of.

        It gives a failure only when Phoenix is not reached. A Phoenix that
        refuses a model still gets the spans: they matter more than a chart,
        and the next batch tries again.
        """
        wanted = [n for n in free_model_names(spans) if n not in self._listed]
        if not wanted:
            return None
        answer = await self._post(address, which_are_listed())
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
            added = await self._post(address, add_free(name))
            if isinstance(added, Failure):
                return added
            taken = was_added(added.content) or taken
        if taken:
            await asyncio.sleep(PRICES_READ_WITHIN_S)
        return None

    async def _send(self, address: str, body: bytes) -> Failure | None:
        answer = await self._request(
            address,
            self._http.post(
                f"{address}/v1/traces",
                content=body,
                headers=_HEADERS,
                timeout=None,
                follow_redirects=False,
            ),
        )
        if isinstance(answer, Failure):
            return answer
        return None if answer.status_code == 200 else _refused(answer.status_code)

    async def _confirm(self, address: str, ids: list[str]) -> Failure | None:
        """Ask for the ids until none is missing or the time to confirm is over."""
        started = self._clock.monotonic()
        missing = ids
        # Each round waits, so the time to confirm runs out and ends the loop.
        for wait in itertools.chain(_WAITS, itertools.repeat(_WAITS[-1])):
            found: set[str] = set()
            for start in range(0, len(missing), _IDS_PER_QUESTION):
                if self._clock.monotonic() - started >= CONFIRM_LIMIT_S:
                    return self._not_confirmed(len(missing) - len(found))
                chunk = missing[start : start + _IDS_PER_QUESTION]
                answer = await self._ask(address, chunk)
                if isinstance(answer, Failure):
                    return answer
                found |= answer
            missing = [span_id for span_id in missing if span_id not in found]
            if not missing:
                return None
            await self._clock.sleep(wait)
        raise AssertionError("the waits never end")

    async def _ask(self, address: str, ids: Sequence[str]) -> set[str] | Failure:
        """Give the ids of the question that Phoenix holds."""
        # Phoenix's plain list of spans gives each span whole, with every text
        # just sent to it. This question gives the ids and nothing else.
        answer = await self._post(address, {"query": _question(ids)})
        if isinstance(answer, Failure):
            return answer
        if answer.status_code != 200:
            message = f"The trace store answered {answer.status_code}."
            return _failure("unavailable", "unknown", message)
        return _ids_in(answer.content, self._project)

    async def _post(self, address: str, asked: JsonObject) -> httpx.Response | Failure:
        return await self._request(
            address,
            self._http.post(
                f"{address}/graphql",
                json=asked,
                timeout=None,
                follow_redirects=False,
            ),
        )

    async def _request(
        self, address: str, call: Awaitable[httpx.Response]
    ) -> httpx.Response | Failure:
        # The library's own limits are per read, so one limit for the whole
        # request is waited here instead.
        try:
            return await asyncio.wait_for(call, self._request_limit_s)
        except TimeoutError:
            return _failure(
                "timeout", "unknown", "The trace store did not answer in time."
            )
        except httpx.RequestError:
            return _failure(
                "unavailable",
                "unknown",
                f"The trace store cannot be reached at {address}.",
            )

    def _not_confirmed(self, count: int) -> Failure:
        return _failure(
            "timeout",
            "unknown",
            f"The trace store took the batch but does not show {count} of its"
            f" spans in project {self._project}. If the trace store was just"
            " started again, this passes by itself. If it stays, the spans are"
            " stored under another project name: delete that project in Phoenix.",
        )


def _refused(status: int) -> Failure:
    """Give what an answer that did not do as asked means to the caller."""
    message = f"The trace store answered {status}."
    if status in _TRY_AGAIN:
        return _failure("unavailable", "unknown", message)
    if 400 <= status <= 499:
        return _failure("invalid_input", "none", message)
    return _failure("fatal", "unknown", message)


def _question(ids: Sequence[str]) -> str:
    # An id is 16 hex characters, so it needs no escape.
    asked = " ".join(
        f's{place}: getSpanByOtelId(spanId: "{span_id}")'
        " { spanId project { name } }"
        for place, span_id in enumerate(ids)
    )
    return f"{{ {asked} }}"


def _ids_in(body: bytes, project: str) -> set[str] | Failure:
    """Give the id of each span held in `project`, or a failure for no such answer."""
    unreadable = _failure(
        "fatal", "unknown", "The trace store's answer cannot be read."
    )
    answers = answered(body)
    if answers is None:
        return unreadable
    found: set[str] = set()
    for span in answers.values():
        # A span it does not hold is null.
        if span is None:
            continue
        span_id = field(span, "spanId")
        if not isinstance(span_id, str):
            return unreadable
        if field(field(span, "project"), "name") == project:
            found.add(span_id)
    return found


def _failure(kind: FailureKind, effect: FailureEffect, message: str) -> Failure:
    return Failure(kind=kind, effect=effect, message=message, source=_SOURCE)
