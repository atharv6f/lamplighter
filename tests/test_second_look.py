"""Why a run that passed is worth a second look, from the facts saved of that run."""

import dataclasses

from lamplighter.core.check_step import verdict_payload
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.second_look import EarlierRun, JobFacts, second_look
from lamplighter.ports import (
    CHECKED_ROW_VERSION,
    CLAIMS,
    CLAIMS_CHECK_HASH,
    CheckVerdict,
    Evidence,
    Failure,
    JsonObject,
    OccurrenceRow,
    TextPart,
)
from tests.kill_kit import with_limits
from tests.run_history import PORTABLE, SESSION, SPEC, History, call

HASH = "1" * 64
ROW = OccurrenceRow(
    key="notes@2026-11-26T07:30:00Z",
    job_id="notes",
    due_at="2026-11-26T07:30:00.000Z",
    state="running",
    reason=None,
    mode="on_time",
    session_id=SESSION,
    deliver_to="telegram",
    jobs_hash="a" * 64,
    job_hash=HASH,
    job_json="{}",
    claimed_at="2026-11-26T07:30:01.000Z",
    ended_at=None,
    v=CHECKED_ROW_VERSION,
    check_hash="2" * 64,
    wake_hash=None,
)
# The job's run before this one, under the same job, check and version.
SAME = EarlierRun(job_hash=HASH, check_hash="2" * 64, wake_hash=None, config=PORTABLE)
UNCHANGED = JobFacts(row=ROW, earlier=SAME)


def passed(history: History) -> RunView:
    """End the run with a pass, and give its view."""
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    view = view_of(history.events)
    assert not isinstance(view, Failure), view
    return view


def reasons(
    history: History, view: RunView, job: JobFacts | None = None
) -> list[JsonObject]:
    return second_look(history.events, view, SPEC, job)


def test_a_plain_pass_has_no_reason() -> None:
    history = History().start()
    assert reasons(history, passed(history)) == []
    job = History().start(trigger="job")
    assert reasons(job, passed(job), UNCHANGED) == []


def test_a_run_that_did_not_pass_has_no_reason_even_with_one() -> None:
    history = History().start(attempt=1)
    history.request()
    history.reply(TextPart(text="Done."))
    failed = CheckVerdict(
        outcome="fail",
        strength="necessary_only",
        measured="none",
        evidence=(Evidence(kind="note", text="Made-up note."),),
        check_id=CLAIMS,
        check_hash=CLAIMS_CHECK_HASH,
        tainted=False,
    )
    history.add("check_verdict", verdict_payload(failed, 1, None))
    view = view_of(history.events)
    assert not isinstance(view, Failure), view
    assert reasons(history, view) == []
    assert reasons(History(), dataclasses.replace(view, verdict=None)) == []


def test_a_pass_after_a_repair_says_so() -> None:
    history = History().start()
    # The view's attempt is what the repair's `run_started` saved.
    repaired = dataclasses.replace(passed(history), attempt=1)
    assert reasons(history, repaired) == [{"reason": "after_repair"}]


def test_a_catch_up_run_ran_late() -> None:
    history = History().start(trigger="job")
    late = JobFacts(row=dataclasses.replace(ROW, mode="catch_up"), earlier=SAME)
    assert reasons(history, passed(history), late) == [{"reason": "ran_late"}]


def test_a_run_that_moved_up_its_ladder_says_so() -> None:
    history = History().start()
    history.chose(model="small")
    history.request()
    history.reply(TextPart(text="Hm."))
    history.chose(model="large", position=1, reason="empty_reply")
    history.add("model_request", {"deadline_ms": 600_000, "model_name": "large"})
    history.reply(TextPart(text="Done."))
    history.checked()
    view = view_of(history.events)
    assert not isinstance(view, Failure), view
    assert reasons(history, view) == [{"reason": "moved_up"}]


def test_a_run_within_a_tenth_of_a_limit_ended_close_to_it() -> None:
    history = History().start()
    view = passed(history)
    # One step of ten is far; nine of ten is within a tenth.
    assert second_look(history.events, view, with_limits(max_steps=10), None) == []
    near = dataclasses.replace(view, step=9)
    assert second_look(history.events, near, with_limits(max_steps=10), None) == [
        {"reason": "near_limit"}
    ]
    # Time is compared in milliseconds, and cost in millionths of a dollar.
    slow = dataclasses.replace(view, used_ms=1_080_000)
    assert reasons(history, slow) == [{"reason": "near_limit"}]
    costly = dataclasses.replace(view, used_micro_dollars=899_999)
    assert reasons(history, costly) == []
    costly = dataclasses.replace(view, used_micro_dollars=900_000)
    assert reasons(history, costly) == [{"reason": "near_limit"}]


def test_a_refused_step_and_flagged_text_point_at_their_first_step() -> None:
    history = History().start()
    first, second = call("call_a"), call("call_b")
    history.request()
    reply = history.reply(first, second, reason="tool_calls")
    history.result(first, "No.", harness="declined")
    history.result(second, "No.", harness="denied")
    history.add(
        "screen_result", {"call_id": "call_b", "result_seq": 0, "outcome": "hit"}
    )
    view = passed(history)
    assert reasons(history, view) == [
        {"reason": "step_refused", "step": f"{SESSION}/{reply.seq}/0"},
        {"reason": "flagged_text", "step": f"{SESSION}/{reply.seq}/1"},
    ]


def test_a_result_the_harness_wrote_for_another_reason_is_no_refusal() -> None:
    history = History().start()
    made = call("call_a")
    history.request()
    history.reply(made, reason="tool_calls")
    history.result(made, "Cut off.", harness="interrupted")
    history.add(
        "screen_result", {"call_id": "call_a", "result_seq": 0, "outcome": "clean"}
    )
    assert reasons(history, passed(history)) == []


def test_an_earlier_run_s_refusal_is_not_this_run_s() -> None:
    history = History().start()
    made = call("call_a")
    history.request()
    history.reply(made, reason="tool_calls")
    history.result(made, "No.", harness="denied")
    history.ready()
    history.end()
    history.start(run_id="run-2", native_id="m2")
    assert reasons(history, passed(history)) == []


def test_the_first_run_since_a_change_says_so() -> None:
    history = History().start(trigger="job")
    view = passed(history)
    first = JobFacts(row=ROW, earlier=None)
    assert reasons(history, view, first) == [{"reason": "first_after_change"}]
    for changed in (
        dataclasses.replace(SAME, job_hash="3" * 64),
        dataclasses.replace(SAME, check_hash=None),
        dataclasses.replace(SAME, wake_hash="4" * 64),
        dataclasses.replace(SAME, config="5" * 64),
    ):
        found = reasons(history, view, JobFacts(row=ROW, earlier=changed))
        assert found == [{"reason": "first_after_change"}], changed
