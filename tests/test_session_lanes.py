"""The lane each session is carried on in, from its first run or its first message."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.session_lanes import (
    CHAT_LANE,
    CODE_LANE,
    COMMENT_LANE,
    LANES,
    SessionLanes,
    lane_of,
)
from lamplighter.ports import (
    COMMENT_CHANNEL,
    Event,
    EventLog,
    Failure,
    InboxEntry,
    WorkspaceAsk,
    to_plain,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, History, inbound, row, stop
from tests.workspace_kit import code_request


def lanes_of(log: EventLog) -> SessionLanes:
    return SessionLanes(log, JobSessions(InMemoryJobLedger()))


ASK = WorkspaceAsk("w" + "1" * 16, code_request())


def coding_row(inbox_id: int, native_id: str) -> InboxEntry:
    return row(inbox_id, dataclasses.replace(inbound(native_id), workspace=ASK))


def coding_run() -> list[Event]:
    history = History()
    history.add("session_started", {"channel": "terminal", "conversation": "s"})
    history.run_id = "run-1"
    history.add(
        "run_started", {"config_id": "c", "trigger": "message", "asked": to_plain(ASK)}
    )
    return history.events


def test_a_first_message_that_asks_for_a_copy_is_the_coding_lane_s() -> None:
    assert lane_of((), (coding_row(1, "m1"),)) == CODE_LANE


def test_a_first_message_that_asks_for_none_is_the_chat_lane_s() -> None:
    assert lane_of((), (row(1, inbound("m1")),)) == CHAT_LANE


def test_a_stop_ahead_of_the_first_message_is_passed_over() -> None:
    assert lane_of((), (row(1, stop("s1")), coding_row(2, "m1"))) == CODE_LANE


def test_with_only_a_stop_waiting_the_lane_cannot_be_told() -> None:
    assert lane_of((), (row(1, stop("s1")),)) is None
    # A stop alone starts the session, with no run.
    started = History()
    started.add("session_started", {"channel": "terminal", "conversation": "s"})
    assert lane_of(started.events, (row(1, stop("s1")),)) is None


def test_a_session_s_first_run_tells_its_lane_whatever_waits() -> None:
    assert lane_of(coding_run(), (row(1, inbound("m2")),)) == CODE_LANE
    chat = History().start().events
    assert lane_of(chat, (coding_row(1, "m2"),)) == CHAT_LANE


def test_a_comment_s_helper_has_a_lane_of_its_own_before_and_after_it_runs() -> None:
    waiting = dataclasses.replace(inbound("c1:1:1"), channel=COMMENT_CHANNEL)
    assert lane_of((), (row(1, waiting),)) == COMMENT_LANE
    started = History()
    started.add("session_started", {"channel": COMMENT_CHANNEL, "conversation": "s"})
    assert lane_of(started.events, ()) == COMMENT_LANE
    # No worker takes it up: the comments' own loop does.
    assert COMMENT_LANE not in LANES


def test_a_lane_told_is_kept_and_one_not_told_is_read_again() -> None:
    loop = in_memory(ModelByRequest(in_order()))
    lanes = lanes_of(loop.log)

    async def scenario() -> list[object]:
        # Not told yet: the chat lane's for now, and not kept.
        waiting = await lanes.lane(SESSION, (row(1, stop("s1")),))
        coding = await lanes.lane(SESSION, (coding_row(2, "m1"),))
        # Told: kept, whatever is asked with later.
        kept = await lanes.lane(SESSION, (row(3, inbound("m2")),))
        return [waiting, coding, kept]

    assert asyncio.run(scenario()) == [CHAT_LANE, CODE_LANE, CODE_LANE]


def test_a_log_that_cannot_be_read_is_given_back() -> None:
    class Unreadable:
        async def read(self, session_id: str, after_seq: int) -> Failure:
            del session_id, after_seq
            return Failure("unavailable", "none", "Made-up.", "test")

    # Only `read` is called, so the rest of the log's port is left out.
    lanes = lanes_of(Unreadable())  # type: ignore[arg-type]
    found = asyncio.run(lanes.lane(SESSION, ()))
    assert isinstance(found, Failure)


def test_a_root_is_claimed_by_one_lane_at_a_time() -> None:
    lanes = lanes_of(in_memory(ModelByRequest(in_order())).log)
    lanes.claim(SESSION)
    assert lanes.is_carried(SESSION)
    with pytest.raises(ValueError, match="already carried"):
        lanes.claim(SESSION)
    lanes.release(SESSION)
    assert not lanes.is_carried(SESSION)
    lanes.claim(SESSION)
