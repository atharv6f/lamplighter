"""What a run read, from its log: how often each tool that only reads worked."""

import asyncio
import dataclasses

from lamplighter.adapters import FakeCheck, HeldCheck, ScriptedReply
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.job_ending import END_JOB, job_run_spec
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.run_reads import reads_of
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import Event, ToolReads
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, History, call
from tests.test_repairs import REPAIRING, ROW, SCRIPT_HASH, TIDY, said
from tests.test_run_rules import USAGE
from tests.waiting_clock import JumpingClock


def called(
    history: History, name: str, failed: bool = False, kind: str = "read"
) -> None:
    """Add one call that ran, with the result that names its intent."""
    made = call(name=name)
    history.step_with(made)
    intent = history.intent(made, kind)
    history.result(made)
    result = history.events[-1]
    history.events[-1] = dataclasses.replace(
        result, cause=intent.event_id, payload={**result.payload, "is_error": failed}
    )


def view(events: list[Event]) -> RunView:
    made = view_of(events)
    assert isinstance(made, RunView), made
    return made


def test_reads_are_counted_by_tool_and_a_change_is_not_one() -> None:
    history = History().start()
    called(history, "mail__find", failed=True)
    called(history, "mail__find")
    called(history, "mail__find")
    called(history, "a_tool", failed=True)
    called(history, "write_file", kind="reversible_write")
    assert view(history.events).reads == (
        ToolReads("a_tool", 0, 1),
        ToolReads("mail__find", 2, 1),
    )


def test_a_call_that_never_ran_read_nothing() -> None:
    history = History().start()
    made = call(name="mail__find")
    history.step_with(made)
    # Refused before it was let run, so it has a result and no intent.
    history.result(made, "That tool is not there.", harness="unknown_tool")
    assert view(history.events).reads == ()
    history.step_with(made)
    history.intent(made, "read")
    # Begun, with no result yet.
    assert reads_of(history.events) == ()


def job_attempt(history: History, place: int) -> None:
    trigger = "job" if place == 0 else "repair"
    history.start("Brief.", f"m{place}", f"run-{place}", trigger=trigger, attempt=place)


def test_a_repair_s_reads_count_the_attempts_before_it_and_no_run_of_yours() -> None:
    history = History(SESSION)
    job_attempt(history, 0)
    called(history, "mail__find")
    history.answered()
    history.start("A question.", "yours", "run-yours")
    called(history, "read_file")
    history.answered()
    job_attempt(history, 1)
    called(history, "mail__find", failed=True)
    assert view(history.events).reads == (ToolReads("mail__find", 1, 1),)


def test_a_job_s_check_is_given_the_looks_a_run_made_and_no_other_free_call() -> None:
    clock = JumpingClock()
    ending = {
        "ending": "done",
        "headline": "Read the made-up note",
        "user_must": "",
        "otherwise": "",
    }
    turns = (
        ScriptedReply((call("c1"),), "tool_calls", USAGE),
        ScriptedReply((call("c2", END_JOB, **ending),), "tool_calls", USAGE),
        said("I read it."),
    )
    loop = in_memory(ModelByRequest(in_order(*turns), clock), clock)
    asyncio.run(loop.inbox.accept(job_inbound(ROW, None)))
    check = FakeCheck({TIDY.name: HeldCheck(SCRIPT_HASH, {"I read it.": "pass"})})
    deps = dataclasses.replace(loop.deps, check=check)
    ended = asyncio.run(run_turn(SESSION, job_run_spec(REPAIRING), deps))
    assert isinstance(ended, TurnEnd), ended
    ((_, result),) = check.calls
    assert result.reads == (ToolReads("wait", 1, 0),)
    assert result.changes == ()
