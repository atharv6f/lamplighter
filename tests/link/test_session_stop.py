"""You stop the run you saw working: one stop row on `mac`, saved only while it runs."""

from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link import ActRow, LinkContext
from lamplighter.app.link.act_runner import Plan, Unchanged
from lamplighter.app.link.session_stop import after_stop, session_stop
from lamplighter.app.link.sessions import ACTS
from lamplighter.core import STOP_COMMAND
from lamplighter.core.event_types import READ_VERSION, RUN_STARTED
from lamplighter.ports import RUN_END, Failure, Inbound, NewEvent, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run

CHAT = "sess-chat"


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def _run_started(bench: ChatBench, run_id: str) -> None:
    payload: JsonObject = {
        "config_id": "c" * 64,
        "code_revision": "0a1b2c3",
        "trigger": "message",
        "attempt": 0,
        "check": {"name": "none", "hash": "h" * 64},
        "kept_here": False,
    }
    bench.save(CHAT, RUN_STARTED, payload, run_id=run_id)


_ENDED: JsonObject = {"reason": "done", "detail": "", "second_look": []}


def _run_ended(bench: ChatBench, run_id: str) -> None:
    bench.save(CHAT, RUN_END, _ENDED, run_id=run_id)


def _working(bench: ChatBench, run_id: str = "run-1") -> None:
    bench.started(CHAT)
    _run_started(bench, run_id)


def _stop(
    bench: ChatBench,
    run_id: str = "run-1",
    session: str = CHAT,
    rows: dict[str, ActRow] | None = None,
) -> object:
    params = records.SessionStopParams(
        session=session, run=run_id, request_id="req-stop"
    )
    runner = bench.runner(ACTS if rows is None else rows)
    return run(runner.run("session.stop", params, CLIENT))


def _stopped(found: object) -> bool:
    assert isinstance(found, dict), found
    stopped = cast(JsonObject, found)["stopped"]
    assert isinstance(stopped, bool), found
    return stopped


def _waiting(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def test_a_stop_of_the_working_run_saves_a_stop_row_and_raises_the_flag(
    bench: ChatBench,
) -> None:
    _working(bench)
    assert _stopped(_stop(bench)) is True
    (row,) = _waiting(bench)
    assert (row.channel, row.conversation, row.kind, row.command) == (
        "mac",
        CHAT,
        "command",
        STOP_COMMAND,
    )
    assert row.native_id == "req-stop" and row.sender.verified
    assert bench.service.stops_asked == [CHAT]
    assert bench.service.woken == ["lanes"]


def test_a_repeat_of_a_stop_saves_no_second_row(bench: ChatBench) -> None:
    _working(bench)
    runner = bench.runner(ACTS)
    params = records.SessionStopParams(session=CHAT, run="run-1", request_id="req-stop")
    first = run(runner.run("session.stop", params, CLIENT))
    again = run(runner.run("session.stop", params, CLIENT))
    assert _stopped(first) is _stopped(again) is True
    assert len(_waiting(bench)) == 1 and bench.requests() == 1


def test_a_run_that_already_ended_is_not_stopped_and_no_row_is_saved(
    bench: ChatBench,
) -> None:
    _working(bench)
    _run_ended(bench, "run-1")
    assert _stopped(_stop(bench)) is False
    assert _waiting(bench) == []
    assert bench.service.stops_asked == [] and bench.service.woken == []
    # The request is remembered, so a repeat gives the same answer.
    assert bench.requests() == 1


def test_a_stop_of_a_run_other_than_the_open_one_stops_nothing(
    bench: ChatBench,
) -> None:
    _working(bench)
    _run_ended(bench, "run-1")
    _run_started(bench, "run-2")
    assert _stopped(_stop(bench, run_id="run-1")) is False
    assert _waiting(bench) == [] and bench.service.stops_asked == []


def test_a_session_with_no_run_yet_stops_nothing(bench: ChatBench) -> None:
    bench.started(CHAT)
    assert _stopped(_stop(bench)) is False
    assert _waiting(bench) == []


def test_a_session_that_never_was_is_refused(bench: ChatBench) -> None:
    found = _stop(bench, session="sess-none")
    assert isinstance(found, Refusal) and found.reason == "no_such", found
    assert bench.requests() == 0


def test_a_run_that_ends_as_the_stop_is_saved_is_not_stopped(
    bench: ChatBench,
) -> None:
    # The run's end is saved after the handler read the run as open and
    # before the stop's save: the stop row would cut the next run.
    _working(bench)

    async def ends_meanwhile(
        context: LinkContext, params: records.SessionStopParams, client: str
    ) -> Plan | Unchanged | Refusal | Failure:
        plan = await session_stop(context, params, client)
        held = await bench.log.read(CHAT, 0)
        assert not isinstance(held, Failure), held
        at = utc_text(bench.clock.now())
        end = NewEvent(RUN_END, READ_VERSION[RUN_END], _ENDED, at, run_id="run-1")
        assert not isinstance(await bench.log.append(CHAT, [end], len(held)), Failure)
        return plan

    rows = {"session.stop": ActRow(handler=ends_meanwhile, after_save=after_stop)}
    assert _stopped(_stop(bench, rows=rows)) is False
    assert _waiting(bench) == []
    assert bench.service.stops_asked == []
    assert bench.requests() == 1
