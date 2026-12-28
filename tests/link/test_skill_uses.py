"""When each skill was used and where, from a made-up log as it is saved."""

import asyncio
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core.link import SkillUses, SkillUseTally
from lamplighter.ports import Event, Failure, NewEvent, ToolCallPart
from lamplighter.ports import owner_records as records
from tests.span_kit import MadeUpLog, MadeUpRun


def loads(run: MadeUpRun, *skills: str) -> list[Event]:
    """Add a step of the run that loads `skills`, and give the results' events."""
    calls = [
        ToolCallPart(f"{skill}-{run.step}", "load_skill", {"name": skill})
        for skill in skills
    ]
    run.request()
    run.reply(*calls, reason="tool_calls")
    return [run.ran(call, "Made-up instructions.") for call in calls]


def names(log: MadeUpLog, run: MadeUpRun, skill: str) -> None:
    """Add a message in the run's session that names `skill`."""
    log.add(run.session, run.run_id, "user_message", {"text": "Go.", "skill": skill})


def tallied(events: Sequence[Event]) -> SkillUseTally:
    tally = SkillUseTally()
    tally.add(events)
    return tally


def test_each_run_that_loaded_a_skill_is_one_use_newest_first() -> None:
    log = MadeUpLog()
    first, second = log.run("sess-a", "run-1"), log.run("sess-b", "run-2")
    first.start()
    (once,) = loads(first, "trips")
    loads(first, "trips")
    first.end()
    second.start()
    (again, _) = loads(second, "trips", "notes")
    tally = tallied(log.events)
    assert tally.uses_of("trips") == (
        records.SkillUse(session="sess-b", at=again.at, asked=False),
        records.SkillUse(session="sess-a", at=once.at, asked=False),
    )
    assert len(tally.uses_of("notes")) == 1
    assert tally.uses_of("never-used") == ()


def test_a_use_is_asked_for_only_in_the_run_whose_message_named_the_skill() -> None:
    log = MadeUpLog()
    first, second = log.run("sess-a", "run-1"), log.run("sess-a", "run-2")
    first.start()
    names(log, first, "trips")
    loads(first, "trips", "notes")
    first.end()
    second.start()
    loads(second, "trips")
    tally = tallied(log.events)
    assert [use.asked for use in tally.uses_of("trips")] == [False, True]
    assert [use.asked for use in tally.uses_of("notes")] == [False]


def test_a_helpers_use_is_told_in_the_session_that_started_it_all() -> None:
    log = MadeUpLog()
    for child, parent in (("sess-b", "sess-a"), ("sess-c", "sess-b")):
        payload = {"parent": {"session_id": parent, "run_id": "run-1"}}
        log.add(child, None, "session_started", payload)
    helper = log.run("sess-c", "run-3")
    helper.start()
    loads(helper, "trips")
    assert [use.session for use in tallied(log.events).uses_of("trips")] == ["sess-a"]


def test_a_rehearsals_load_is_no_use() -> None:
    log = MadeUpLog()
    run = log.run()
    run.add("run_started", {"trigger": "shadow"})
    loads(run, "trips")
    assert tallied(log.events).uses_of("trips") == ()


def test_a_deleted_sessions_uses_are_forgotten() -> None:
    log = MadeUpLog()
    for session, run_id in (("sess-a", "run-1"), ("sess-b", "run-2")):
        run = log.run(session, run_id)
        run.start()
        loads(run, "trips")
        run.end()
    log.add("sess-a", None, "session_deleted", {"session": "sess-a"})
    assert [use.session for use in tallied(log.events).uses_of("trips")] == ["sess-b"]


def test_the_reader_counts_a_chat_brought_back_and_no_helper_of_a_deleted_one() -> None:
    made = MadeUpLog()
    for session in ("sess-a", "sess-b"):
        run = made.run(session, f"run-{session}")
        run.start()
        loads(run, "trips")
    # This log keeps what a store puts aside, so its helper's events are read too.
    made.add("sess-c", None, "session_started", {"parent": {"session_id": "sess-b"}})
    helper = made.run("sess-c", "run-helper")
    helper.start()
    loads(helper, "trips")
    for kind, session in (
        ("session_deleted", "sess-a"),
        ("session_deleted", "sess-b"),
        ("session_brought_back", "sess-a"),
    ):
        made.add("service", None, kind, {"session": session})
    log = InMemoryEventLog({}, 200_000)

    async def counted() -> list[str]:
        places: dict[str, int] = {}
        for event in made.events:
            after = places.get(event.session_id, 0)
            saved = await log.append(event.session_id, [saved_again(event)], after)
            assert not isinstance(saved, Failure), saved
            places[event.session_id] = after + 1
        tally = await SkillUses(log).caught_up()
        assert not isinstance(tally, Failure), tally
        return [use.session for use in tally.uses_of("trips")]

    assert asyncio.run(counted()) == ["sess-a"]


def saved_again(event: Event) -> NewEvent:
    """Give the event as a store is asked to save it."""
    return NewEvent(
        type=event.type,
        v=event.v,
        payload=event.payload,
        at=event.at,
        run_id=event.run_id,
        step=event.step,
        # Only a message carries the id it was saved under.
        event_id=event.event_id if event.type == "user_message" else None,
    )


def test_the_reader_reads_on_from_where_it_was_to_the_logs_end() -> None:
    made = MadeUpLog()
    # The second part is longer than one read of the log gives.
    for number in range(1, 151):
        run = made.run("sess-a", f"run-{number}")
        run.start()
        loads(run, "trips")
        run.end()
    first = [event for event in made.events if event.run_id in (None, "run-1")]
    log = InMemoryEventLog({}, 200_000)
    uses = SkillUses(log)

    async def counted(events: Sequence[Event], after: int) -> int:
        saved = await log.append("sess-a", [saved_again(e) for e in events], after)
        assert not isinstance(saved, Failure), saved
        tally = await uses.caught_up()
        assert not isinstance(tally, Failure), tally
        return len(tally.uses_of("trips"))

    async def scenario() -> tuple[int, int]:
        rest = made.events[len(first) :]
        assert len(rest) > 1_000
        return await counted(first, 0), await counted(rest, len(first))

    assert asyncio.run(scenario()) == (1, 150)


def test_a_chat_counts_once_and_a_jobs_run_not_at_all() -> None:
    log = MadeUpLog()
    log.add("sess-job", None, "session_started", {"job": "job-1"})
    for session, run_id in (
        ("sess-a", "run-1"),
        ("sess-a", "run-2"),
        ("sess-b", "run-3"),
        ("sess-job", "run-4"),
    ):
        run = log.run(session, run_id)
        run.start()
        loads(run, "trips")
        run.end()
    tally = tallied(log.events)
    assert len(tally.uses_of("trips")) == 4
    assert tally.chats_of("trips") == 2
    assert tally.chats_of("never-used") == 0
