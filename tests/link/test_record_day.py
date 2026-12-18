"""`record.day`: one UTC day of the log, as the report counts it, with its runs."""

import dataclasses

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryLedger,
    InMemoryMemoryStore,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.record_day import BAD_DAY, record_day
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.app.report import AUDIT_DUE
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.event_types import CHECK_VERDICT, MODEL_REQUEST, MODEL_RESPONSE
from lamplighter.ports import RUN_END, Event, EventLog, Failure, NewEvent, event_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.verdict import CheckVerdict, Evidence
from tests.link.made_events import Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run

DAY = "2026-12-01"
_DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


def _verdict(log: Log, outcome: str, run_id: str) -> Event:
    verdict = CheckVerdict(
        outcome=outcome,  # type: ignore[arg-type]
        strength="necessary_only",
        measured="none",
        evidence=(Evidence(kind="note", text="Made-up note."),),
        check_id="made-up-check",
        check_hash="b" * 64,
        tainted=False,
    )
    return log.in_run(CHECK_VERDICT, verdict_payload(verdict, 0, None), run_id=run_id)


def _asked(log: Log) -> Event:
    # The request names the model it was sent to, as the loop saves it.
    payload: JsonObject = {"model_name": "made-up", "model": "made-up-model"}
    return log.in_run(MODEL_REQUEST, payload)


def _a_day() -> list[Event]:
    # Two runs: one asked twice, once with no reply, and passed; one still works.
    log = Log()
    return [
        log.started(),
        log.run("run-1"),
        _asked(log),
        log.replied(cost=30),
        _asked(log),
        _verdict(log, "pass", "run-1"),
        log.in_run(RUN_END, _DONE, run_id="run-1"),
        log.run("run-2"),
    ]


async def _save(log: EventLog, *events: Event) -> None:
    # A reply names the request it answers, as the loop saves it.
    asked: dict[str, int] = {}
    for event in events:
        if event.type == MODEL_REQUEST:
            asked[event.session_id] = event.seq
        cause = (
            event_id_for(event.session_id, asked[event.session_id])
            if event.type == MODEL_RESPONSE
            else None
        )
        new = NewEvent(
            type=event.type,
            v=event.v,
            payload=event.payload,
            at=event.at,
            run_id=event.run_id,
            cause=cause,
        )
        saved = await log.append(event.session_id, [new], event.seq - 1)
        assert saved == event.seq, saved


def _context(*events: Event, bench: InMemoryLedger | None = None) -> LinkContext:
    log = InMemoryEventLog({}, 200_000)
    run(_save(log, *events))
    parts = DeveloperParts(
        memory=InMemoryMemoryStore(), jobs=InMemoryJobLedger(), bench=bench
    )
    return dataclasses.replace(context_of(log), own=OwnParts([parts]))


def _day(context: LinkContext, day: str = DAY) -> records.RecordDayReturns:
    found = run(record_day(context, records.RecordDayParams(day=day)))
    assert isinstance(found, records.RecordDayReturns), found
    return found


def test_each_model_is_counted_as_the_report_counts_it() -> None:
    (model,) = _day(_context(*_a_day())).models
    assert (model.model, model.calls, model.cost) == ("made-up-model", 1, 30)
    assert (model.tokens_in, model.tokens_cached, model.tokens_out) == (15, 2, 5)


def test_a_call_with_no_saved_reply_is_counted_apart() -> None:
    assert _day(_context(*_a_day())).no_reply_calls == 1


def test_the_verdicts_are_counted_by_outcome() -> None:
    assert _day(_context(*_a_day())).checks == {"pass": 1}


def test_the_runs_are_those_that_started_or_ended_that_day_as_folded() -> None:
    found = _day(_context(*_a_day()))
    assert [(run.id, run.state) for run in found.runs] == [
        ("run-1", "ended"),
        ("run-2", "working"),
    ]
    assert found.runs[0].verdict is not None
    assert found.runs[0].verdict.outcome == "pass"


def test_another_day_counts_nothing_of_this_one() -> None:
    found = _day(_context(*_a_day()), day="2026-12-02")
    assert (found.models, found.runs, found.checks) == ((), (), {})
    assert found.lines[0].text == "Day 2026-12-02, 00:00 to 24:00 UTC"


def test_the_lines_are_the_report_as_the_harness_words_it() -> None:
    found = _day(_context(*_a_day()))
    texts = [line.text.strip() for line in found.lines]
    assert texts[0] == "Day 2026-12-01, 00:00 to 24:00 UTC"
    assert "Steps: 2" in texts
    assert {line.source for line in found.lines} == {"harness"}
    # No book was given, so the audit is not spoken of.
    assert AUDIT_DUE not in texts


def test_a_book_with_no_labels_says_the_audit_is_due() -> None:
    found = _day(_context(*_a_day(), bench=InMemoryLedger()))
    assert AUDIT_DUE in [line.text.strip() for line in found.lines]


def test_a_model_with_a_reply_that_has_no_price_has_no_cost() -> None:
    log = Log()
    events = [
        log.started(),
        log.run("run-1"),
        _asked(log),
        log.replied(cost=30),
        _asked(log),
        log.replied(cost=None),
    ]
    (model,) = _day(_context(*events)).models
    assert (model.calls, model.cost) == (2, None)


def test_a_day_not_written_plainly_is_a_bad_request() -> None:
    context = _context(*_a_day())
    for day in ("20261201", "2026-12-1", "yesterday", "2026-13-01"):
        found = run(record_day(context, records.RecordDayParams(day=day)))
        assert isinstance(found, Refusal) and found.reason == "bad_request", day
        assert found.message.text == BAD_DAY


def test_a_log_that_fails_is_a_fault() -> None:
    class Broken(InMemoryEventLog):
        async def head(self) -> int | Failure:
            return Failure("fatal", "none", "made-up fault", "made-up")

    context = dataclasses.replace(_context(), log=Broken({}, 200_000))
    found = run(record_day(context, records.RecordDayParams(day=DAY)))
    assert isinstance(found, Failure)


def test_a_run_begun_the_day_before_counts_on_the_day_it_ended() -> None:
    log = Log()
    started, begun = log.started(), log.run("run-1")
    early = [
        dataclasses.replace(e, at="2026-11-30T23:59:00.000Z") for e in (started, begun)
    ]
    ended = log.in_run(RUN_END, _DONE, run_id="run-1")
    found = _day(_context(*early, ended))
    assert [(run.id, run.state) for run in found.runs] == [("run-1", "ended")]
    assert _day(_context(*early, ended), day="2026-11-30").runs[0].id == "run-1"
