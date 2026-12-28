"""Asking the model again at one saved step: the request as sent, once, no tool run."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator, Callable, Mapping
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog
from lamplighter.app.link import (
    LinkContext,
    LongWork,
    OwnParts,
    Plan,
    Progress,
    SignalHub,
    Started,
)
from lamplighter.app.link.ask_again import BY, NOT_WHOLE, rerun_ask_again
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.wire_reruns import Asker, RerunParts
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import ModelEntry
from lamplighter.core import DailyCaps, DayCaps, Held, Prices, TurnEnd
from lamplighter.core.event_types import MODEL_REQUEST, MODEL_RESPONSE, SPEND_NOTED
from lamplighter.ports import (
    RUN_STARTED,
    ErrorEvent,
    Event,
    Failure,
    JsonObject,
    JsonValue,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    NewEvent,
    TextEvent,
    service_session_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_wire import read_result
from tests.fake_clock import FakeClock
from tests.link.no_operations import NoOperations
from tests.link.test_notices import context_of
from tests.loop_kit import Loop
from tests.model_by_request import PROFILE, ModelByRequest
from tests.run_history import SESSION
from tests.sqlite.helpers import opened
from tests.test_context_step import SMALL, Reader, asked, reading

LIMIT = 200_000
NAME = "made-up"
# What the made-up model's second call cost when the run sent it.
SECOND_COST = 4304
PAID = ModelEntry(NAME, PROFILE, Prices(1_000, 100, 1_250, 5_000), None)
HERE = ModelEntry(NAME, dataclasses.replace(PROFILE, stays_on_mac=True), None, None)


# Changes the saved run gets, each of an event's payload: None drops it.
type Saved = Callable[[Event], JsonObject | None]


def as_ran(event: Event) -> JsonObject | None:
    return event.payload


def private(event: Event) -> JsonObject | None:
    if event.type == RUN_STARTED:
        return {**event.payload, "private": True}
    return event.payload


def only_here(event: Event) -> JsonObject | None:
    if event.type == RUN_STARTED:
        return {**event.payload, "on_this_mac": True}
    return event.payload


class StoppedAtSecondCall:
    """Saves the run as if it was stopped during its second call: no reply came."""

    def __init__(self) -> None:
        self.replies = 0

    def __call__(self, event: Event) -> JsonObject | None:
        if event.type == MODEL_RESPONSE:
            self.replies += 1
        return None if self.replies >= 2 else event.payload


def before_whole_requests(event: Event) -> JsonObject | None:
    if event.type == MODEL_REQUEST:
        return {k: v for k, v in event.payload.items() if k != "max_output"}
    return event.payload


def ran(
    saved: Saved = as_ran, profile: ModelProfile = PROFILE, pages: int = 2
) -> tuple[Loop, ModelByRequest, str]:
    """Run a chat that reads `pages` pages, as the model the asker asks again would.

    A run saved otherwise is the same run, copied with each event changed
    as `saved` says: the made-up model is the only one, so a run that is
    private in fact would find no model.
    """
    model = ModelByRequest(Reader(pages), profile=profile)
    loop = reading(model)
    # The run's settings name the model with the profile it has.
    first, *rest = SMALL.models
    spec = dataclasses.replace(
        SMALL, models=(dataclasses.replace(first, profile=profile), *rest)
    )
    ended = asyncio.run(asked(loop, spec))
    assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
    if saved is not as_ran:
        loop = dataclasses.replace(loop, log=copied(loop, saved))
    return loop, model, ended.run_id


def copied(loop: Loop, saved: Saved) -> InMemoryEventLog:
    log = InMemoryEventLog({}, LIMIT)
    events = asyncio.run(loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure), events
    seq = 0
    for event in events:
        payload = saved(event)
        if payload is None:
            continue
        # A user message keeps the id made from its channel, as the log
        # asks; the others are made again from their place, as before.
        own_id = event.event_id if event.type == "user_message" else None
        new = NewEvent(
            event.type,
            event.v,
            payload,
            event.at,
            event.run_id,
            cause=event.cause,
            event_id=own_id,
        )
        found = asyncio.run(log.append(SESSION, [new], seq))
        assert not isinstance(found, Failure), found
        seq += 1
    return log


@dataclasses.dataclass
class Bench:
    """A finished run, and an asker on a store whose caps count what it spends."""

    loop: Loop
    sent: ModelByRequest
    run_id: str
    log: SqliteEventLog
    asker: Asker
    client: list[ModelClient]
    closed: list[bool]

    def plan(self, step: int = 2) -> Plan | Refusal | Failure:
        params = records.RerunAskAgainParams(run=self.run_id, step=step, request_id="r")
        return asyncio.run(rerun_ask_again(self.context(), params, "app"))

    def context(self, served: bool = True) -> LinkContext:
        # The service's context holds the asker; the reader's holds none.
        parts = RunRecordParts(
            effects=self.loop.ledger,
            blobs=self.loop.blobs,
            undoer=None,
            summarized_by=frozenset(),
        )
        own = OwnParts([parts, RerunParts(self.asker if served else None)])
        return dataclasses.replace(context_of(self.loop.log), own=own)

    def notes(self) -> list[JsonObject]:
        events = asyncio.run(self.log.read(service_session_id(), 0))
        assert not isinstance(events, Failure), events
        return [event.payload for event in events if event.type == SPEND_NOTED]


def bench(
    tmp_path: Path,
    entry: ModelEntry = PAID,
    saved: Saved = as_ran,
    keep_here: bool = False,
    down: Mapping[str, datetime] | None = None,
    profile: ModelProfile = PROFILE,
    pages: int = 2,
) -> Bench:
    loop, model, run_id = ran(saved, profile, pages)
    clock = FakeClock()
    connection = opened(tmp_path / "state.db")
    log = SqliteEventLog(connection, {}, LIMIT)
    caps = DailyCaps(
        log, clock, Held(DayCaps(10_000_000, 100)), lambda: ZoneInfo("UTC")
    )
    client: list[ModelClient] = [ModelByRequest(Reader(pages), profile=profile)]
    closed: list[bool] = []

    async def close() -> None:
        closed.append(True)

    asker = Asker(
        entries=(entry,),
        # The clients as they are when asked: a test that empties `client`
        # takes the key away.
        models=lambda: ModelSet(
            clients={NAME: client[0]} if client else {},
            health={},
            close=close,
        ),
        keep_here=lambda: keep_here,
        caps=caps,
        acts=SqliteActStore(connection, clock, LIMIT),
        models_down=lambda: down or {},
        clock=clock,
    )
    return Bench(loop, model, run_id, log, asker, client, closed)


def worked(
    plan: Plan | Refusal | Failure, cancel: bool = False
) -> JsonValue | Refusal | Failure:
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    progress = Progress("op-ask", LongWork(NoOperations(), FakeClock(), SignalHub()))
    if cancel:
        progress.ask_cancel()
    started = plan.way.work

    async def carried() -> JsonValue | Refusal | Failure:
        return await started(progress)

    return asyncio.run(carried())


def asked_again(given: JsonValue | Refusal | Failure) -> records.AskedAgain:
    assert not isinstance(given, Refusal | Failure | None), given
    found = read_result(records.AskedAgain, given)
    assert isinstance(found, records.AskedAgain), found
    return found


def refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal) and found.reason == reason, found


def test_the_request_is_sent_again_as_it_was_and_answered_the_same_way(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path, HERE)
    plan = b.plan(2)
    # On this Mac it costs nothing: the request is the press.
    assert isinstance(plan, Plan) and plan.facts == {"paid": False}
    assert plan.statement == ()
    found = asked_again(worked(plan))
    again = b.client[0]
    assert isinstance(again, ModelByRequest)
    [request] = again.requests
    # The whole request as it was sent, but that it is one call, with no
    # retry.
    assert request.retries == 0
    assert (
        dataclasses.replace(request, retries=SMALL.model_retries)
        == (b.sent.requests[1])
    )
    assert found.same and found.calls == ("page",)
    assert found.reply.source == "model"
    # Beside it, what the saved reply asked for and wrote: a call, no words.
    assert found.first_calls == ("page",)
    assert found.first_reply is not None and found.first_reply.text == ""
    assert found.first_reply.source == "model"
    # The set of clients is closed after, and a model on this Mac notes no spend.
    assert b.closed == [True, True]
    assert b.notes() == []


def test_a_paid_model_says_what_the_call_cost_first_and_notes_what_it_spent(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    plan = b.plan(2)
    assert isinstance(plan, Plan) and plan.facts == {"paid": True}
    [line] = plan.statement
    assert "$0.0043" in line.text and line.source == "harness"
    assert "or less while the provider still holds the prompt in its cache" in line.text
    found = asked_again(worked(plan))
    assert found.cost is not None and found.cost > 0
    assert b.notes() == [{"micro_dollars": found.cost, "runs": 0, "by": BY}]


def test_a_reply_that_asks_for_other_calls_is_not_the_same(tmp_path: Path) -> None:
    b = bench(tmp_path)
    # Asked again with three pages to read, the model's first call is the same
    # but its later ones are not: step 3 now reads a page instead of ending.
    b.client[0] = ModelByRequest(Reader(3))
    found = asked_again(worked(b.plan(3)))
    assert not found.same
    assert found.calls == ("page",)
    # The first time, step 3 asked for nothing and wrote its answer.
    assert found.first_calls == ()
    assert found.first_reply is not None
    assert found.first_reply.text == "Read them all."


def test_a_private_run_or_keeping_work_here_asks_no_paid_model(tmp_path: Path) -> None:
    refused(bench(tmp_path / "a", saved=private).plan(), "goes_out")
    refused(bench(tmp_path / "b", keep_here=True).plan(), "goes_out")
    # A private run's step is asked again on this Mac.
    assert isinstance(bench(tmp_path / "c", HERE, saved=private).plan(), Plan)


def test_a_model_on_this_mac_that_is_down_is_refused(tmp_path: Path) -> None:
    down = {NAME: datetime(2026, 12, 1)}
    refused(bench(tmp_path, HERE, down=down).plan(), "local_model_down")


def test_a_paid_model_past_today_s_cap_is_refused(tmp_path: Path) -> None:
    b = bench(tmp_path)
    caps = DailyCaps(b.log, FakeClock(), Held(DayCaps(0, 100)), lambda: ZoneInfo("UTC"))
    b.asker = dataclasses.replace(b.asker, caps=caps)
    # No cap holds a model on this Mac.
    refused(b.plan(), "cap_reached")


def test_a_model_no_longer_in_the_settings_and_a_step_not_made_are_no_such(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    b.asker = dataclasses.replace(b.asker, entries=())
    refused(b.plan(), "no_such")
    refused(bench(tmp_path / "b").plan(9), "no_such")


def test_the_reader_asks_no_model(tmp_path: Path) -> None:
    b = bench(tmp_path)
    params = records.RerunAskAgainParams(run=b.run_id, step=1, request_id="r")
    found = asyncio.run(rerun_ask_again(b.context(served=False), params, "app"))
    refused(found, "not_offered")


def test_a_cancel_asks_nothing_and_notes_nothing(tmp_path: Path) -> None:
    b = bench(tmp_path)
    assert worked(b.plan(), cancel=True) is None
    again = b.client[0]
    assert isinstance(again, ModelByRequest) and again.requests == []
    assert b.notes() == [] and b.closed == [True, True]


class Failing:
    """A model whose call fails at once, after it may have spent."""

    @property
    def profile(self) -> ModelProfile:
        return PROFILE

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        del request
        failure = Failure(
            kind="unavailable", effect="none", message="made-up", source="t"
        )
        yield ErrorEvent(failure=failure, model_reported=None, skipped=0)

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        del request
        return 0


def test_a_call_that_fails_is_refused_and_its_spend_counted_as_unknown(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    b.client[0] = Failing()
    refused(worked(b.plan()), "service_fault")
    assert b.notes() == [{"micro_dollars": None, "runs": 0, "by": BY}]
    # On this Mac, a model that does not answer is down.
    here = bench(tmp_path / "b", HERE)
    here.client[0] = Failing()
    refused(worked(here.plan()), "local_model_down")


def test_a_paid_model_whose_key_is_not_held_is_refused_before_the_challenge(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)

    async def close() -> None:
        b.closed.append(True)

    b.asker = dataclasses.replace(
        b.asker, models=lambda: ModelSet(clients={}, health={}, close=close)
    )
    refused(b.plan(), "not_offered")
    assert b.closed == [True]


def test_an_entry_that_now_names_another_model_is_no_such(tmp_path: Path) -> None:
    moved = dataclasses.replace(PAID, profile=dataclasses.replace(PROFILE, model="x"))
    refused(bench(tmp_path, moved).plan(), "no_such")


def test_a_run_asked_to_stay_on_this_mac_asks_no_paid_model(tmp_path: Path) -> None:
    refused(bench(tmp_path, saved=only_here).plan(), "goes_out")


def test_a_step_saved_before_requests_were_kept_whole_is_not_sent(
    tmp_path: Path,
) -> None:
    found = bench(tmp_path, saved=before_whole_requests).plan()
    refused(found, "no_such")
    assert isinstance(found, Refusal) and found.message.text == NOT_WHOLE


def test_a_step_with_no_saved_reply_is_never_the_same(tmp_path: Path) -> None:
    b = bench(tmp_path, HERE, saved=StoppedAtSecondCall())
    found = asked_again(worked(b.plan(2)))
    assert found.calls == ("page",) and not found.same
    assert found.first_reply is None and found.first_calls is None


class Waiting:
    """A paid model that has the request, then answers only when stopped."""

    @property
    def profile(self) -> ModelProfile:
        return PROFILE

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        del request
        yield TextEvent(index=0, text="Made-up")
        await asyncio.sleep(3600)

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        del request
        return 0


def test_a_paid_call_stopped_while_it_answers_is_counted_as_unpriced(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    b.client[0] = Waiting()
    plan = b.plan()
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    progress = Progress("op-ask", LongWork(NoOperations(), FakeClock(), SignalHub()))
    started = plan.way.work

    async def scene() -> JsonValue | Refusal | Failure:
        task = asyncio.ensure_future(started(progress))
        await asyncio.sleep(0.05)
        progress.ask_cancel()
        return await asyncio.wait_for(task, timeout=5)

    assert asyncio.run(scene()) is None
    assert b.notes() == [{"micro_dollars": None, "runs": 0, "by": BY}]


def _sent_again(b: Bench) -> ModelRequest:
    again = b.client[0]
    assert isinstance(again, ModelByRequest)
    [request] = again.requests
    return request


def test_a_request_marked_for_the_cache_is_sent_again_with_its_marks(
    tmp_path: Path,
) -> None:
    cached = dataclasses.replace(PROFILE, cache_hints=2)
    b = bench(tmp_path, HERE, profile=cached)
    sent = b.sent.requests[1]
    assert sent.cache_hints, "the run should mark its request for the cache"
    asked_again(worked(b.plan(2)))
    assert _sent_again(b).cache_hints == sent.cache_hints


def test_a_summary_step_is_asked_again_with_as_little_thinking(
    tmp_path: Path,
) -> None:
    # A run that reads many pages sums up on the way: its summary request
    # has no tools, and asks for as little thinking as there is.
    thinks = dataclasses.replace(
        PROFILE, efforts=("low", "medium", "high"), usual_effort="medium"
    )
    b = bench(tmp_path, HERE, profile=thinks, pages=24)
    step = next(
        n for n, request in enumerate(b.sent.requests, start=1) if not request.tools
    )
    sent = b.sent.requests[step - 1]
    assert sent.effort == "low"
    asked_again(worked(b.plan(step)))
    request = _sent_again(b)
    assert dataclasses.replace(request, retries=sent.retries) == sent


@pytest.mark.parametrize("was_private", [True, False])
def test_a_step_is_private_as_its_own_run_was_whatever_runs_came_after(
    tmp_path: Path, was_private: bool
) -> None:
    b = bench(tmp_path, saved=private) if was_private else bench(tmp_path)
    events = asyncio.run(b.loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure), events
    started = next(event for event in events if event.type == RUN_STARTED)
    later = NewEvent(
        RUN_STARTED,
        started.v,
        {**started.payload, "private": not was_private},
        started.at,
        "run-later",
    )
    appended = asyncio.run(b.loop.log.append(SESSION, [later], len(events)))
    assert not isinstance(appended, Failure), appended
    if was_private:
        refused(b.plan(), "goes_out")
    else:
        assert isinstance(b.plan(), Plan)


def test_a_step_with_no_saved_reply_is_not_the_same_even_with_no_calls(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path, HERE, saved=StoppedAtSecondCall())
    # Asked again with one page to read, the model ends at step 2.
    b.client[0] = ModelByRequest(Reader(1))
    found = asked_again(worked(b.plan(2)))
    assert found.calls == () and not found.same


def test_a_key_taken_away_after_the_press_is_refused_and_asks_nothing(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    plan = b.plan()
    b.client.clear()
    refused(worked(plan), "not_offered")
    assert b.notes() == []
