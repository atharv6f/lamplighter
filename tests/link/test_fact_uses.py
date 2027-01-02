"""Which runs had each fact, from a made-up log as it is saved."""

import asyncio
from dataclasses import replace

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core.link import MOST_USES, FactUses, FactUseTally
from lamplighter.ports import Event, Failure, JsonObject, NewEvent
from lamplighter.ports import owner_records as records

FACT = "m-3f2a9c1e5b7d"
OTHER = "m-000000000002"
AT = "2026-11-28T10:04:12.311Z"


def _event(
    session: str, seq: int, kind: str, payload: JsonObject, run: str | None
) -> Event:
    return Event(
        session_id=session,
        seq=seq,
        pos=seq,
        event_id=f"{session}-{seq}",
        type=kind,
        v=1,
        payload=payload,
        at=AT,
        run_id=run,
        step=None,
        duration_ms=None,
        cause=None,
    )


def _snapshot(session: str, seq: int, run: str, *listed: str) -> Event:
    return _event(session, seq, "memory_snapshot", {"listed": list(listed)}, run)


def _started(session: str, seq: int, run: str) -> Event:
    return _event(session, seq, "run_started", {}, run)


def _recalled(session: str, seq: int, run: str, *found: str) -> Event:
    payload: JsonObject = {"memory": {"item_ids": list(found)}}
    return _event(session, seq, "tool_result", payload, run)


def _use(session: str, run: str, looked_up: bool) -> records.FactUse:
    return records.FactUse(session=session, run=run, at=AT, looked_up=looked_up)


def test_every_run_of_a_session_given_the_index_had_its_facts() -> None:
    tally = FactUseTally()
    tally.add(
        [
            _started("s-a", 1, "r1"),
            _snapshot("s-a", 2, "r1", FACT),
            _started("s-a", 3, "r2"),
            _started("s-b", 1, "r3"),
        ]
    )
    assert tally.uses_of(FACT) == (_use("s-a", "r2", False), _use("s-a", "r1", False))
    assert tally.uses_of(OTHER) == ()


def test_a_fact_only_kept_runs_are_given_is_counted_for_those_alone() -> None:
    def started(seq: int, run: str, kept_here: bool) -> Event:
        return _event("s-a", seq, "run_started", {"kept_here": kept_here}, run)

    def index(seq: int, run: str, kept_here: bool, *listed: str) -> Event:
        payload: JsonObject = {"listed": list(listed), "kept_here": kept_here}
        return _event("s-a", seq, "memory_snapshot", payload, run)

    tally = FactUseTally()
    tally.add(
        [
            index(1, "r1", False, OTHER),
            started(2, "r1", False),
            index(3, "r2", True, FACT),
            started(4, "r2", True),
            started(5, "r3", False),
            started(6, "r4", True),
        ]
    )
    assert tally.uses_of(FACT) == (_use("s-a", "r4", False), _use("s-a", "r2", False))
    assert tally.uses_of(OTHER) == (_use("s-a", "r3", False), _use("s-a", "r1", False))
    deleted = _event("other", 1, "session_deleted", {"session": "s-a"}, None)
    tally.add([deleted, started(7, "r5", True), started(8, "r6", False)])
    assert tally.uses_of(FACT) == () and tally.uses_of(OTHER) == ()


def test_a_recall_is_a_look_up_and_a_run_is_named_once() -> None:
    tally = FactUseTally()
    tally.add(
        [
            _snapshot("s-a", 1, "r1", FACT),
            _recalled("s-a", 2, "r1", FACT, OTHER),
            _recalled("s-a", 3, "r1", OTHER),
        ]
    )
    # The run had FACT at its start too: that it looked it up says more.
    assert tally.uses_of(FACT) == (_use("s-a", "r1", True),)
    assert tally.uses_of(OTHER) == (_use("s-a", "r1", True),)


def test_a_run_given_a_fact_after_it_looked_it_up_keeps_the_look_up() -> None:
    tally = FactUseTally()
    tally.add([_recalled("s-a", 1, "r1", FACT), _snapshot("s-a", 2, "r1", FACT)])
    assert tally.uses_of(FACT) == (_use("s-a", "r1", True),)


def test_a_run_given_its_facts_twice_keeps_the_first_time() -> None:
    later = replace(_snapshot("s-a", 2, "r1", FACT), at="2026-11-28T11:00:00Z")
    tally = FactUseTally()
    tally.add([_snapshot("s-a", 1, "r1", FACT), later])
    assert tally.uses_of(FACT) == (_use("s-a", "r1", False),)


def test_the_facts_looked_up_last_are_named_once_each_newest_first() -> None:
    def recalled(minute: int, run: str, fact: str) -> Event:
        at = f"2026-11-28T10:{minute:02}:00.000Z"
        return replace(_recalled("s-a", minute, run, fact), at=at)

    tally = FactUseTally()
    ids = [f"m-{n}" for n in range(1, 8)]
    tally.add([recalled(n, f"r{n}", each) for n, each in enumerate(ids, 1)])
    # The first is looked up again, then given to a later run at its start.
    tally.add([recalled(20, "r20", ids[0]), _snapshot("s-b", 1, "r21", ids[0])])
    tally.add([_snapshot("s-b", 2, "r22", OTHER)])
    found = tally.last_looked_up({*ids, OTHER} - {"m-7"})
    assert [memory_id for memory_id, _use in found] == [
        "m-1",
        "m-6",
        "m-5",
        "m-4",
        "m-3",
    ]
    assert found[0][1].run == "r20"


def test_a_deleted_session_s_runs_are_named_no_more() -> None:
    tally = FactUseTally()
    tally.add([_snapshot("s-a", 1, "r1", FACT), _snapshot("s-b", 1, "r2", FACT)])
    tally.add([_event("service", 5, "session_deleted", {"session": "s-a"}, None)])
    tally.add([_started("s-a", 2, "r9")])
    assert tally.uses_of(FACT) == (_use("s-b", "r2", False),)


def test_only_the_newest_uses_are_kept() -> None:
    tally = FactUseTally()
    tally.add([_recalled("s-a", n, f"r{n}", FACT) for n in range(1, MOST_USES + 11)])
    uses = tally.uses_of(FACT)
    assert len(uses) == MOST_USES
    assert uses[0].run == f"r{MOST_USES + 10}" and uses[-1].run == "r11"


def test_the_reader_counts_what_was_saved_after_its_first_call() -> None:
    log = InMemoryEventLog({}, 200_000)
    uses = FactUses(log)

    async def save(seq: int, kind: str, payload: JsonObject, run: str) -> None:
        made = NewEvent(type=kind, v=1, payload=payload, at=AT, run_id=run)
        assert await log.append("s-a", [made], seq - 1) == seq

    async def scenario() -> None:
        await save(1, "session_started", {"channel": "mac"}, "r1")
        assert await uses.of(FACT) == ()
        await save(2, "memory_snapshot", {"listed": [FACT]}, "r1")
        assert await uses.of(FACT) == (_use("s-a", "r1", False),)

    asyncio.run(scenario())


def test_a_log_longer_than_one_read_is_read_to_its_end() -> None:
    log = InMemoryEventLog({}, 200_000)
    uses = FactUses(log)
    # More runs than one read of the log gives, so the tally must read on.
    runs = 1_500

    async def scenario() -> tuple[records.FactUse, ...]:
        first = NewEvent(
            type="memory_snapshot", v=1, payload={"listed": [FACT]}, at=AT, run_id="r0"
        )
        later = [
            NewEvent(type="run_started", v=1, payload={}, at=AT, run_id=f"r{n}")
            for n in range(1, runs + 1)
        ]
        assert await log.append("s-a", [first, *later], 0) == runs + 1
        found = await uses.of(FACT)
        assert not isinstance(found, Failure), found
        return found

    found = asyncio.run(scenario())
    assert len(found) == MOST_USES
    assert found[0] == _use("s-a", f"r{runs}", False)
