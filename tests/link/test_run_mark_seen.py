"""`run.mark_seen`: you mark runs as seen, in each one's own session."""

from pathlib import Path

import pytest

from lamplighter.app.link.run_get import run_get
from lamplighter.app.link.run_mark_seen import NO_RUN
from lamplighter.app.link.sessions import ACTS
from lamplighter.core.event_types import RUN_SEEN
from lamplighter.ports import RUN_END, Failure, side_log_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import save_made
from tests.link.made_events import Log

OTHER = "o" * 64
DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    made = chat_bench(tmp_path)
    one, other = Log(), Log(session=OTHER)
    first = (one.started(), one.run("run-1"), one.in_run(RUN_END, DONE, "run-1"))
    run(save_made(made.log, *first, one.run("run-2")))
    run(save_made(made.log, other.started(), other.run("run-other")))
    return made


def _mark(bench: ChatBench, *runs: str, request_id: str = "req-1") -> object:
    params = records.RunMarkSeenParams(runs=runs, request_id=request_id)
    return run(bench.runner(ACTS).run("run.mark_seen", params, CLIENT))


def _marks(bench: ChatBench, session: str) -> list[list[object]]:
    side = bench.events(side_log_id(session))
    found: list[list[object]] = []
    for event in side:
        if event.type == RUN_SEEN:
            assert event.payload["session"] == session
            runs = event.payload["runs"]
            assert isinstance(runs, list)
            found.append(list(runs))
    return found


def _seen(bench: ChatBench, run_id: str) -> bool:
    found = run(run_get(bench.context, records.RunGetParams(run=run_id)))
    assert isinstance(found, records.RunGetReturns), found
    return found.run.seen


def test_each_session_gets_one_mark_of_its_own_runs(bench: ChatBench) -> None:
    answer = _mark(bench, "run-1", "run-other", "run-2", "run-1")

    assert isinstance(answer, dict), answer
    assert isinstance(answer["at_pos"], int) and answer["at_pos"] > 0
    session = Log().session
    assert _marks(bench, session) == [["run-1", "run-2"]]
    assert _marks(bench, OTHER) == [["run-other"]]
    assert [_seen(bench, one) for one in ("run-1", "run-2", "run-other")] == [
        True,
        True,
        True,
    ]


def test_a_run_never_saved_marks_none(bench: ChatBench) -> None:
    found = _mark(bench, "run-1", "run-none")

    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == (
        "no_such",
        NO_RUN.format(run="run-none"),
    )
    assert _marks(bench, Log().session) == []
    assert not _seen(bench, "run-1")


def test_no_run_named_saves_nothing(bench: ChatBench) -> None:
    assert isinstance(_mark(bench), dict)
    assert _marks(bench, Log().session) == []


def test_a_repeat_marks_nothing_again(bench: ChatBench) -> None:
    first = _mark(bench, "run-1")

    assert _mark(bench, "run-1") == first
    assert _marks(bench, Log().session) == [["run-1"]]


def test_a_mark_is_taken_in_safe_mode(bench: ChatBench) -> None:
    bench.service.safe = True

    assert isinstance(_mark(bench, "run-2"), dict)
    assert _seen(bench, "run-2")


def test_a_failed_read_of_the_runs_is_a_fault(bench: ChatBench) -> None:
    failure = Failure(
        kind="unavailable", effect="none", message="made-up.", source="made-up"
    )

    async def fails(run_id: str) -> Failure:
        del run_id
        return failure

    bench.log.session_of_run = fails  # type: ignore[method-assign]

    assert _mark(bench, "run-1") == failure
