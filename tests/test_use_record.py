"""What a run took, and what a deleted chat had spent, read from saved events."""

from dataclasses import replace

import pytest

from lamplighter.core.chat_helpers import SavedSession
from lamplighter.core.deleted_session import sessions_deleted
from lamplighter.core.deleted_use import (
    Spent,
    spent_before_delete,
    spent_by,
)
from lamplighter.core.use_record import (
    ModelName,
    RunUse,
    covered,
    runs_of,
    waited,
    work_of,
)
from lamplighter.ports import Event
from tests.span_kit import START_MS, MadeUpLog, MadeUpRun, tool_call

OPUS = ModelName("made-up-1", "Opus")
AT = "2026-11-26T09:00:00.000Z"


def only_run(log: MadeUpLog) -> RunUse:
    (run,) = runs_of(log.events).values()
    return run


def begun() -> tuple[MadeUpLog, MadeUpRun]:
    log = MadeUpLog()
    run = log.run()
    run.start("Tea?")
    run.request(label="Opus")
    return log, run


def test_a_run_s_calls_are_kept_with_the_model_that_asked_for_them() -> None:
    log, run = begun()
    call = tool_call("c1", "shell")
    run.reply(call, reason="tool_calls", cost=700, duration_ms=2_000)
    run.intent(call)
    run.result(call, failure_kind="unavailable", duration_ms=500)
    run.end("limit")
    found = only_run(log)
    (model,), (tool,) = found.models, found.tools
    assert (model.model, model.cost, model.ms) == (OPUS, 700, 2_000)
    assert (model.fresh, model.cached, model.written) == (110, 40, 20)
    assert (tool.name, tool.model, tool.ms, tool.failed) == ("shell", OPUS, 500, True)
    assert (found.said, found.reason, found.trigger) == ("Tea?", "limit", "message")


def test_a_summary_is_a_model_call_like_any_other() -> None:
    log, run = begun()
    run.reply(cost=None)
    run.summary(1)
    assert [call.cost for call in only_run(log).models] == [None, 1_234]


def test_a_call_you_said_no_to_is_no_call_that_ran() -> None:
    log, run = begun()
    call = tool_call("c1", "shell")
    run.reply(call, reason="tool_calls")
    run.result(call, harness="declined")
    assert only_run(log).tools == []


def test_work_counts_things_side_by_side_once_and_never_the_wait() -> None:
    log, run = begun()
    first, second = tool_call("c1", "web_search"), tool_call("c2", "web_fetch")
    run.reply(first, second, reason="tool_calls", duration_ms=2_000, at_ms=2_000)
    run.add("approval_asked", {"approval_id": "a1"}, at_ms=2_000)
    said = {"approval_id": "a1", "answer": "yes", "answered_by": "you"}
    run.add("approval_answered", said, at_ms=62_000)
    run.intent(first)
    run.intent(second)
    run.result(first, duration_ms=1_000, at_ms=63_000)
    run.result(second, duration_ms=1_500, at_ms=64_000)
    found = only_run(log)
    # The second ran from 62.5 s to 64 s, and half a second of it was shared.
    assert [(work.tool, work.ms) for work in work_of(found)] == [
        (None, 2_000),
        ("web_search", 1_000),
        ("web_fetch", 1_000),
    ]
    assert waited(found.questions) == 60_000
    assert found.questions[0].answer == "yes"


def test_a_question_is_closed_by_the_run_s_end_and_adds_nothing_while_open() -> None:
    log, run = begun()
    run.add("approval_asked", {"approval_id": "a1"}, at_ms=1_000)
    assert waited(only_run(log).questions) == 0
    run.end("cancelled", at_ms=5_000)
    found = only_run(log)
    assert waited(found.questions) == 4_000
    assert found.questions[0].answer == "none"


def test_a_question_a_rehearsal_answers_was_never_put_to_you() -> None:
    log, run = begun()
    run.add("approval_asked", {"approval_id": "a1"})
    said = {"approval_id": "a1", "answer": "no", "answered_by": "shadow"}
    run.add("approval_answered", said)
    assert only_run(log).questions == []


def test_spans_are_covered_whatever_their_order() -> None:
    assert covered([(5, 9), (0, 4), (3, 6), (20, 21)]) == 10
    assert covered([]) == 0


def test_what_a_deleted_chat_spent_is_kept_by_the_quarter_hour_and_model() -> None:
    log, run = begun()
    # The kit's log begins at 07:35:12, so 10 minutes on is the next quarter.
    run.reply(cost=700, duration_ms=2_000, at_ms=3_000)
    run.request(label="Opus")
    run.reply(cost=None, duration_ms=1_000, at_ms=5_000)
    run.request(label="Opus")
    run.reply(cost=50, duration_ms=1_000, at_ms=600_000)
    (saved,) = sessions_deleted([SavedSession("sess-a", log.events)], AT).events
    kept = spent_before_delete(_as_event(saved.payload))
    first = START_MS - START_MS % 900_000
    assert kept == spent_by(log.events)
    assert kept == (
        Spent(first, ModelName("", "unknown"), runs=1),
        Spent(first, OPUS, micro_dollars=700, unpriced=1, ms=3_000),
        Spent(first + 900_000, OPUS, micro_dollars=50, ms=1_000),
    )
    assert "Tea" not in str(saved.payload)


@pytest.mark.parametrize("trigger", ["shadow", "comment"])
def test_the_money_of_a_run_the_day_does_not_count_is_kept(trigger: str) -> None:
    log, run = begun()
    run.reply(cost=700)
    events = [
        replace(e, payload={**e.payload, "trigger": trigger})
        if e.type == "run_started"
        else e
        for e in log.events
    ]
    assert [(row.micro_dollars, row.runs) for row in spent_by(events)] == [(700, 0)]


def test_a_deleted_helper_s_time_is_left_to_the_chat_it_worked_for() -> None:
    log = MadeUpLog()
    parent = {"session_id": "sess-a", "run_id": "run-1"}
    started = {"channel": "terminal", "mode": None, "parent": parent}
    log.add("helper", None, "session_started", started)
    run = log.run("helper", "run-2")
    run.start()
    run.request(label="Opus")
    run.reply(cost=700, duration_ms=2_000)
    rows = spent_by(log.events)
    assert (sum(r.micro_dollars for r in rows), sum(r.ms for r in rows)) == (700, 0)


def _as_event(payload: object) -> Event:
    return MadeUpLog().add("service", None, "session_deleted", payload)
