"""`run.get`: one run by its id, from whichever session it started in."""

from lamplighter.app.link import LinkContext
from lamplighter.app.link.run_get import run_get
from lamplighter.core.event_types import RUN_SEEN
from lamplighter.ports import RUN_END, Event, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.made_events import Log
from tests.link.test_session_reads import run, saved

_DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


def _get(
    context: LinkContext, run_id: str
) -> records.RunGetReturns | Refusal | Failure:
    return run(run_get(context, records.RunGetParams(run=run_id)))


def _found(context: LinkContext, run_id: str) -> records.Run:
    found = _get(context, run_id)
    assert isinstance(found, records.RunGetReturns), found
    return found.run


def _two_runs(log: Log) -> list[Event]:
    return [
        log.started(),
        log.run("run-1"),
        log.in_run(RUN_END, _DONE, run_id="run-1"),
        log.run("run-2"),
    ]


def test_a_run_is_given_as_its_newest_change_left_it() -> None:
    context = saved(*_two_runs(Log()))
    first = _found(context, "run-1")
    assert (first.id, first.state) == ("run-1", "ended")
    assert _found(context, "run-2").state == "working"


def test_a_run_is_found_in_its_own_session_among_others() -> None:
    one, other = Log(), Log(session="o" * 64)
    events = [*_two_runs(one), other.started(), other.run("run-other")]
    found = _found(saved(*events), "run-other")
    assert (found.id, found.session) == ("run-other", "o" * 64)


def test_the_answer_is_read_at_the_log_head() -> None:
    events = _two_runs(Log())
    found = _get(saved(*events), "run-1")
    assert isinstance(found, records.RunGetReturns), found
    assert found.at_pos == events[-1].pos


def test_a_run_never_saved_is_no_such() -> None:
    found = _get(saved(*_two_runs(Log())), "run-none")
    assert isinstance(found, Refusal) and found.reason == "no_such", found


def test_a_run_marked_seen_is_given_seen_however_old() -> None:
    log = Log()
    seen = log.side(RUN_SEEN, {"session": log.session, "runs": ["run-1", "run-2"]})
    context = saved(*_two_runs(log), seen, log.in_run(RUN_END, _DONE, run_id="run-2"))
    # The first run is older than the fold's own; both are marked.
    assert _found(context, "run-1").seen
    assert _found(context, "run-2").seen


def test_a_run_no_mark_names_is_not_seen() -> None:
    log = Log()
    seen = log.side(RUN_SEEN, {"session": log.session, "runs": ["run-2"]})
    context = saved(*_two_runs(log), seen)
    assert not _found(context, "run-1").seen
