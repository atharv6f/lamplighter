"""The capability `developer` on the fake service: a small made-up record to read.

The fake's record is one chat whose one run asked the model twice. Its
events are read from the world's saved changes' place, so a page asks
again after it. A run the record does not hold is refused, as the
service refuses it. The trace viewer is down in the fake, so the app can
show why a trace is not there.
"""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from lamplighter.core.link import marked
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Agent,
    DecisionRow,
    MachineryGetParams,
    MachineryGetReturns,
    ModelDay,
    RecordDayParams,
    RecordDayReturns,
    RecordDecisionsParams,
    RecordDecisionsReturns,
    RecordEventsParams,
    RecordEventsReturns,
    RecordSentParams,
    RecordSentReturns,
    RecordTraceParams,
    RecordTraceReturns,
    SavedEvent,
    SentPart,
    SessionTraceParams,
    SessionTraceReturns,
    StoreSize,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

SESSION = "f" * 64
RUN = "made-up-run"
DAY = "2026-12-01"
_EVENTS = (
    ("session_started", {"channel": "mac", "mode": "auto"}),
    ("run_started", {"trigger": "message"}),
    ("user_message", {"text": "What is on today?", "outside": False}),
    ("model_request", {"model": "made-up-model", "size_bytes": 900}),
    ("model_response", {"text": "Nothing is on today."}),
    ("run_end", {"reason": "done", "detail": ""}),
)
_NO_RUN = "No run has that id."
_NO_SESSION = "No session has that id."
_DOWN = "Phoenix isn't running"


def _chat_trace(at_pos: Callable[[], int]) -> "Handler":
    async def trace(params: SessionTraceParams) -> SessionTraceReturns | Refusal:
        if params.session != SESSION:
            return refusal("no_such", _NO_SESSION)
        why = marked(_DOWN, "harness")
        return SessionTraceReturns(address=None, why_not=why, at_pos=at_pos())

    return trace


def developer_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `developer`."""

    def at_pos() -> int:
        return len(service.world.changes)

    async def events(params: RecordEventsParams) -> RecordEventsReturns:
        limit = params.limit or len(_EVENTS)
        saved = _saved(params)
        return RecordEventsReturns(
            events=tuple(saved[:limit]), more=len(saved) > limit, at_pos=at_pos()
        )

    async def sent(params: RecordSentParams) -> RecordSentReturns | Refusal:
        return _sent(params, at_pos())

    async def decisions(params: RecordDecisionsParams) -> RecordDecisionsReturns:
        row = DecisionRow(
            at=f"{DAY}T09:00:04.000Z",
            session=SESSION,
            run=RUN,
            step=None,
            tool="current_time",
            action_class="read",
            decision="allow",
            rule="made-up-rule",
            flagged=False,
        )
        rows = (row,) if params.rule in (None, "made-up-rule") else ()
        return RecordDecisionsReturns(
            rows=rows,
            by_rule={"made-up-rule": 1},
            by_ending={},
            next=None,
            at_pos=at_pos(),
        )

    async def trace(params: RecordTraceParams) -> RecordTraceReturns | Refusal:
        if params.run != RUN:
            return refusal("no_such", _NO_RUN)
        why = marked(_DOWN, "harness")
        return RecordTraceReturns(address=None, why_not=why, at_pos=at_pos())

    async def day(params: RecordDayParams) -> RecordDayReturns:
        counted = params.day == DAY
        return RecordDayReturns(
            models=(_model_day(),) if counted else (),
            runs=(),
            checks={},
            no_reply_calls=0,
            lines=(marked(f"Day {params.day}, 00:00 to 24:00 UTC", "harness"),),
            at_pos=at_pos(),
        )

    async def machinery(params: MachineryGetParams) -> MachineryGetReturns:
        return MachineryGetReturns(
            cache_ppm=250_000,
            models=(_model_day(),),
            repeats=0,
            cuts=1,
            first_word_seconds=0.9,
            first_word_seconds_at_first=0.7,
            sizes=(StoreSize(name="events", bytes=4_096, rows=len(_EVENTS)),),
            agents=(
                Agent(label="local.lamplighter.service", what="service", running=True),
                Agent(label="local.lamplighter.model", what="model", running=False),
            ),
            at_pos=at_pos(),
        )

    return {
        "record.events": events,
        "record.sent": sent,
        "record.decisions": decisions,
        "record.trace": trace,
        "session.trace": _chat_trace(at_pos),
        "record.day": day,
        "machinery.get": machinery,
    }


def _sent(params: RecordSentParams, at_pos: int) -> RecordSentReturns | Refusal:
    if params.run != RUN:
        return refusal("no_such", _NO_RUN)
    if params.step != 1:
        return refusal("no_such", "This run made 1 model calls.")
    return RecordSentReturns(
        model="made-up-model",
        parts=(
            SentPart(role="system", text=marked("You help.", "harness"), cached=True),
            SentPart(
                role="user", text=marked("What is on today?", "you"), cached=False
            ),
        ),
        tools=("current_time",),
        removed=(),
        config="c" * 64,
        at_pos=at_pos,
    )


def _saved(params: RecordEventsParams) -> list[SavedEvent]:
    # The record's events after the place asked, of the session or run asked.
    if params.session not in (None, SESSION) or params.run not in (None, RUN):
        return []
    return [
        SavedEvent(
            pos=place,
            session=SESSION,
            seq=place,
            event_type=kind,
            v=1,
            at=f"{DAY}T09:00:0{place}.000Z",
            payload=payload,
        )
        for place, (kind, payload) in enumerate(_EVENTS, start=1)
        if place > (params.after or 0)
    ]


def _model_day() -> ModelDay:
    return ModelDay(
        model="made-up-model",
        calls=1,
        seconds=1.5,
        tokens_in=300,
        tokens_cached=75,
        tokens_out=20,
        cost=40,
    )
