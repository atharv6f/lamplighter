"""The mode a new session starts in: a chat your default, a helper its parent's."""

import asyncio
import dataclasses
from typing import cast

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.core import run_turn
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION, SESSION_STARTED
from lamplighter.core.next_move import STOP_COMMAND
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.core.policy import MODE_READ_ONLY
from lamplighter.core.starting_mode import starting_mode
from lamplighter.ports import (
    JOBS_CHANNEL,
    SHADOW_CHANNEL,
    Event,
    EventLog,
    Failure,
    Inbound,
    JsonObject,
    JsonValue,
    NewEvent,
    SubRunOrigin,
    side_log_id,
)
from lamplighter.ports.owner_records import PermissionMode
from tests.question_kit import Scene, acted, asks, of_type, put, results, scene_of
from tests.run_history import SESSION, SPEC, inbound
from tests.schedule_kit import job, jobs_file, utc

PARENT = "parent-session"
AT = "2026-12-01T09:00:00.000Z"


def helper_row() -> Inbound:
    origin = SubRunOrigin(PARENT, "run-1", 3, "read_pages", 1)
    return dataclasses.replace(inbound("h1", "Read the page."), sub_run=origin)


def started(mode: PermissionMode | None) -> NewEvent:
    payload: JsonObject = {"channel": "terminal", "conversation": PARENT, "mode": mode}
    return NewEvent(SESSION_STARTED, READ_VERSION[SESSION_STARTED], payload, AT)


def changed(to: PermissionMode, was: PermissionMode | None) -> NewEvent:
    payload: JsonObject = {
        "session": PARENT,
        "to": to,
        "was": was,
        "by": "you",
        "client": "made-up client",
    }
    return NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, AT)


def mode_for(
    row: Inbound,
    parent: list[NewEvent],
    side: list[NewEvent],
    default: PermissionMode = "ask",
) -> PermissionMode | None | Failure:
    scene = scene_of()
    scene.loop.default_mode = lambda: default

    async def run() -> PermissionMode | None | Failure:
        log = scene.loop.log
        if parent:
            assert not isinstance(await log.append(PARENT, parent, 0), Failure)
        if side:
            assert not isinstance(
                await log.append(side_log_id(PARENT), side, 0), Failure
            )
        return await starting_mode(row, scene.loop.deps)

    try:
        return asyncio.run(run())
    finally:
        scene.close()


def test_a_chat_starts_in_your_default_mode() -> None:
    assert mode_for(inbound("m1", "Hello."), [], [], default="ask") == "ask"
    assert mode_for(inbound("m1", "Hello."), [], [], default="read_only") == "read_only"


def test_a_helper_starts_in_the_mode_in_force_in_its_parent() -> None:
    parent = [started("ask")]
    assert mode_for(helper_row(), parent, [], default="auto") == "ask"
    tightened = [changed("read_only", "ask")]
    assert mode_for(helper_row(), parent, tightened, default="auto") == "read_only"


def test_a_helper_of_a_session_from_before_modes_starts_in_auto() -> None:
    assert mode_for(helper_row(), [started(None)], [], default="read_only") == "auto"


def test_a_rehearsal_saves_no_mode_of_its_own() -> None:
    row = dataclasses.replace(inbound("r1", "Do the job."), channel=SHADOW_CHANNEL)
    assert mode_for(row, [], [], default="read_only") is None


def job_mode_for(
    mode: PermissionMode, claimed: bool = True, ledger: bool = True
) -> PermissionMode | None | Failure:
    """The mode a job's first row starts its session in, with its row claimed."""
    scene = scene_of()
    scene.loop.default_mode = lambda: "ask"
    found = dataclasses.replace(job("notes", every_minutes=60), permission_mode=mode)
    row = facts_of(found, jobs_file(found), {}, utc("2026-12-01 09:00")).claimed(
        utc("2026-12-01 09:00"), "on_time"
    )
    held = InMemoryJobLedger()
    assert row.session_id is not None
    first = dataclasses.replace(
        inbound(row.key, "Do the job."),
        channel=JOBS_CHANNEL,
        conversation=row.session_id,
    )

    async def run() -> PermissionMode | None | Failure:
        if claimed:
            assert await held.record_tick([row], {}, ()) is None
        deps = dataclasses.replace(scene.loop.deps, jobs=held if ledger else None)
        return await starting_mode(first, deps)

    try:
        return asyncio.run(run())
    finally:
        scene.close()


def test_a_job_s_session_starts_in_its_job_s_own_mode() -> None:
    assert job_mode_for("read_only") == "read_only"
    assert job_mode_for("ask") == "ask"
    # Not your default, which a chat would take.
    assert job_mode_for("auto") == "auto"


def test_a_job_s_session_with_no_row_in_the_ledger_is_a_store_fault() -> None:
    found = job_mode_for("ask", claimed=False)
    assert isinstance(found, Failure)
    assert found.kind == "fatal"


def test_with_no_ledger_a_job_s_first_row_saves_no_mode() -> None:
    assert job_mode_for("read_only", ledger=False) is None


class ParentUnread:
    """The loop's log, whose read of the parent's own stream fails."""

    def __init__(self, log: EventLog) -> None:
        self._log = log

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        if session_id == PARENT:
            return Failure(
                kind="unavailable", effect="none", message="made up", source="Test"
            )
        return await self._log.read(session_id, after_seq)


def test_a_helper_whose_parent_cannot_be_read_is_not_started() -> None:
    scene = scene_of()

    async def run() -> PermissionMode | None | Failure:
        deps = dataclasses.replace(
            scene.loop.deps,
            log=cast(EventLog, ParentUnread(scene.loop.log)),
        )
        return await starting_mode(helper_row(), deps)

    try:
        found = asyncio.run(run())
    finally:
        scene.close()
    assert isinstance(found, Failure) and found.message == "made up"


def first_mode(row: Inbound, default: PermissionMode) -> JsonValue:
    """Give the mode the session `row` starts saves, through a turn of the loop."""
    scene = scene_of()
    scene.loop.default_mode = lambda: default

    async def body(scene: Scene) -> None:
        await scene.say(row)
        await scene.turn()

    (first,) = of_type(acted(scene, body), SESSION_STARTED)
    return first.payload["mode"]


def test_a_session_whose_first_row_is_a_stop_saves_your_default_too() -> None:
    stop = dataclasses.replace(
        inbound("s1", "/stop"), kind="command", command=STOP_COMMAND
    )
    assert first_mode(stop, "ask") == "ask"


def test_a_job_s_session_started_by_the_loop_saves_no_mode() -> None:
    job = dataclasses.replace(inbound("j1", "Do the job."), channel=JOBS_CHANNEL)
    assert first_mode(job, "read_only") is None


def test_a_chat_started_read_only_refuses_a_change_and_saves_its_mode() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    scene.loop.default_mode = lambda: "read_only"

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        await scene.turn()

    events = acted(scene, body)
    (first,) = of_type(events, SESSION_STARTED)
    assert first.payload["mode"] == "read_only"
    (result,) = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", MODE_READ_ONLY)
    assert scene.world.texts == {}
    assert events[0].session_id == SESSION


def test_a_job_made_read_only_refuses_a_change_and_says_by_which_rule() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    # Your default would allow the change: the job's own mode is what holds.
    scene.loop.default_mode = lambda: "auto"
    found = dataclasses.replace(
        job("notes", every_minutes=60), permission_mode="read_only"
    )
    row = facts_of(found, jobs_file(found), {}, utc("2026-12-01 09:00")).claimed(
        utc("2026-12-01 09:00"), "on_time"
    )
    # The loop's scene runs one session, so the job's row names it.
    row = dataclasses.replace(row, session_id=SESSION)
    held = InMemoryJobLedger()

    async def body(scene: Scene) -> None:
        assert await held.record_tick([row], {}, ()) is None
        await scene.say(
            dataclasses.replace(inbound(row.key, "Write it."), channel=JOBS_CHANNEL)
        )
        await run_turn(SESSION, SPEC, dataclasses.replace(scene.loop.deps, jobs=held))

    events = acted(scene, body)
    (first,) = of_type(events, SESSION_STARTED)
    assert first.payload["mode"] == "read_only"
    (result,) = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", MODE_READ_ONLY)
    assert scene.world.texts == {}


def test_a_later_change_of_your_default_moves_no_session_that_exists() -> None:
    scene = scene_of(asks(put("notes", "made-up")), asks(put("notes", "again", "c2")))
    scene.loop.default_mode = lambda: "auto"

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        await scene.turn()
        scene.loop.default_mode = lambda: "read_only"
        await scene.say(inbound("m2", "Write it again."))
        await scene.turn()

    acted(scene, body)
    assert scene.world.texts == {"notes": "again"}
