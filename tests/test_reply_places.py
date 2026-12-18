"""Where a session's messages go: its first channel, or the place of its newest move."""

import asyncio

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryJobLedger
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.ports import (
    SUB_RUN_CHANNEL,
    EventLog,
    Failure,
    JsonObject,
    NewEvent,
    SubRunOrigin,
    side_log_id,
    to_plain,
)
from tests.run_history import AT

ROOT, CHILD = "sess-root", "c" + "1" * 24
ORIGIN = SubRunOrigin(ROOT, "run-1", 7, "read_pages", 1)


async def _started(log: EventLog, session_id: str, payload: JsonObject) -> None:
    saved = await log.append(
        session_id, (NewEvent("session_started", 1, payload, AT),), 0
    )
    assert not isinstance(saved, Failure), saved


async def _moved(log: EventLog, session_id: str, to: str, was: str) -> None:
    # As the link saves a move: in the session's side log, after whatever
    # the owner did to it before.
    side = side_log_id(session_id)
    events = await log.read(side, 0)
    assert not isinstance(events, Failure), events
    payload: JsonObject = {"session": session_id, "to": to, "was": was, "by": "you"}
    moved = NewEvent("session_moved", 1, payload, AT)
    saved = await log.append(side, (moved,), len(events))
    assert not isinstance(saved, Failure), saved


def _places(log: EventLog) -> ReplyPlaces:
    return ReplyPlaces(log, JobSessions(InMemoryJobLedger()))


def test_a_session_never_moved_sends_where_its_first_message_came_from() -> None:
    # The terminal is a client of the link now, so a chat it began before
    # is on the Mac.
    async def scenario() -> list[str | None | Failure]:
        log = InMemoryEventLog({}, 20_000)
        for session_id, channel in (("a", "telegram"), ("b", "terminal"), ("c", "mac")):
            await _started(log, f"sess-{session_id}", {"channel": channel})
        places = _places(log)
        return [await places.channel_of(f"sess-{name}") for name in "abc"]

    assert asyncio.run(scenario()) == ["telegram", "mac", "mac"]


def test_the_newest_move_decides_and_counts_from_the_next_ask() -> None:
    async def scenario() -> list[str | None | Failure]:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "telegram"})
        places = _places(log)
        seen = [await places.channel_of(ROOT)]
        await _moved(log, ROOT, "mac", "phone")
        seen.append(await places.channel_of(ROOT))
        await _moved(log, ROOT, "phone", "mac")
        seen.append(await places.channel_of(ROOT))
        return seen

    assert asyncio.run(scenario()) == ["telegram", "mac", "telegram"]


def test_a_terminal_session_moved_back_to_the_mac_is_on_the_mac() -> None:
    async def scenario() -> list[str | None | Failure]:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "terminal"})
        places = _places(log)
        await _moved(log, ROOT, "phone", "mac")
        seen = [await places.channel_of(ROOT)]
        await _moved(log, ROOT, "mac", "phone")
        seen.append(await places.channel_of(ROOT))
        return seen

    assert asyncio.run(scenario()) == ["telegram", "mac"]


def test_a_child_follows_its_parent_s_move() -> None:
    async def scenario() -> str | None | Failure:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "mac"})
        parent = to_plain(ORIGIN)
        await _started(log, CHILD, {"channel": SUB_RUN_CHANNEL, "parent": parent})
        places = _places(log)
        assert await places.channel_of(CHILD) == "mac"
        await _moved(log, ROOT, "phone", "mac")
        return await places.channel_of(CHILD)

    assert asyncio.run(scenario()) == "telegram"


def test_a_session_not_started_has_no_channel() -> None:
    log = InMemoryEventLog({}, 20_000)
    assert asyncio.run(_places(log).channel_of("sess-never-seen")) is None


def test_a_move_to_a_place_it_does_not_know_is_passed_over() -> None:
    async def scenario() -> str | None | Failure:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "terminal"})
        await _moved(log, ROOT, "phone", "mac")
        await _moved(log, ROOT, "watch", "phone")
        return await _places(log).channel_of(ROOT)

    assert asyncio.run(scenario()) == "telegram"


class _ReadFails(InMemoryEventLog):
    """A log whose every read fails, as a drive that went away."""

    async def read(self, session_id: str, after_seq: int) -> Failure:
        return Failure("unavailable", "none", "made up: the drive", "test")


def test_a_session_s_own_channel_is_none_for_a_child_alone() -> None:
    async def scenario() -> list[str | None | Failure]:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "telegram"})
        parent = to_plain(ORIGIN)
        await _started(log, CHILD, {"channel": SUB_RUN_CHANNEL, "parent": parent})
        places = _places(log)
        return [await places.own_channel_of(each) for each in (ROOT, CHILD, "sess-x")]

    assert asyncio.run(scenario()) == ["telegram", None, None]


def test_a_failed_read_of_a_session_s_own_channel_is_its_failure() -> None:
    found = asyncio.run(_places(_ReadFails({}, 20_000)).own_channel_of(ROOT))
    assert isinstance(found, Failure)
