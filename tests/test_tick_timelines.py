"""Every occurrence the jobs imply ends with one row, under any timeline.

Each timeline runs 21 days of 15 second ticks on a made-up clock, with
sleeps of the Mac from 6 minutes to 30 hours, steps of the wall clock back
and forward, changes of the jobs, and kills before the ledger's write,
after it, between the inbox rows, and before a row is settled. You skip
due times ahead of the tick, and start runs by hand between ticks, as the
link does. After each kill the start puts every claimed row's message in
the inbox again, as the service does. The ledger is the fake, the inbox
the real SQLite one, so its unique key is the one under test.
"""

import asyncio
import contextlib
import dataclasses
import random
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteInbox, open_database
from lamplighter.core import by_hand_row
from lamplighter.core.schedule import occurrence_key, occurrences
from lamplighter.core.tick import TickPlan, tick
from lamplighter.ports import (
    Failure,
    Inbound,
    OccurrenceRow,
    ScheduledJob,
    Sender,
    utc_text,
)
from tests.schedule_kit import job, paused

START = datetime(2026, 3, 1, tzinfo=UTC)
TICK = timedelta(seconds=15)
DAYS = 21

type Planner = Callable[
    [
        tuple[ScheduledJob, ...],
        Mapping[str, str],
        Mapping[str, str],
        datetime,
        Set[str],
        Mapping[str, str | None],
        Set[tuple[str, str]],
    ],
    TickPlan,
]
# The chance, at each tick, that you skip a due time ahead, and that you
# start a run by hand.
SKIP_CHANCE = 0.01
BY_HAND_CHANCE = 0.002

JOBS = (
    job("tidy", times=("02:30", "03:00")),
    job("hourly", every_minutes=60, catch_up_hours=1),
    job("week", times=("01:30",), days=("mon", "thu", "sun")),
    job("once", once="2026-03-08 02:15"),
    job("quarter", every_minutes=15, catch_up_hours=0),
)
ZONES = ("America/New_York", "Europe/London", "Asia/Kolkata", "Pacific/Auckland")


class Killed(Exception):
    """The process died here."""


@dataclass
class World:
    """What survives a kill: the ledger, the inbox, the runs, and the oracle's notes."""

    ledger: InMemoryJobLedger
    inbox: SqliteInbox
    rnd: random.Random
    kill_chance: float
    now: datetime = START
    # Seconds the runs have had, which a step of the wall clock does not move.
    elapsed: float = 0.0
    runs_end: dict[str, float] = field(default_factory=dict[str, float])
    ended: set[str] = field(default_factory=set[str])
    new_accepts: dict[str, int] = field(default_factory=dict[str, int])
    frontier: dict[str, datetime] = field(default_factory=dict[str, datetime])
    newest_key: dict[str, datetime] = field(default_factory=dict[str, datetime])
    implied: set[str] = field(default_factory=set[str])
    # The due times you skipped, by job id and saved time, and the keys of
    # the runs you started by hand.
    skips: set[tuple[str, str]] = field(default_factory=set[tuple[str, str]])
    by_hand: set[str] = field(default_factory=set[str])
    problems: list[str] = field(default_factory=list[str])

    def maybe_kill(self) -> None:
        if self.rnd.random() < self.kill_chance:
            raise Killed


def versions(rnd: random.Random) -> list[tuple[ScheduledJob, ...]]:
    """A few versions of the jobs: some taken out, put back, and turned off."""
    zone = rnd.choice(ZONES)
    made: list[tuple[ScheduledJob, ...]] = []
    for number in range(4):
        kept: list[ScheduledJob] = []
        for found in JOBS:
            roll = rnd.random()
            if number and roll < 0.2:
                continue
            there = dataclasses.replace(found, zone=zone)
            kept.append(paused(there) if number and roll < 0.3 else there)
        made.append(tuple(kept))
    return made


def inbound_for(key: str, at: str) -> Inbound:
    return Inbound(
        channel="jobs",
        native_id=key,
        conversation="not-used-here",
        sender=Sender(id="jobs", verified=True),
        kind="message",
        text="the brief",
        sent_at=at,
        received_at=at,
    )


async def ok[T](result: "T | Failure", world: World, where: str) -> T:
    if isinstance(result, Failure):
        world.problems.append(f"{where}: {result.kind} {result.message}")
        raise Killed
    return result


async def start_runs(world: World, rows: Sequence[OccurrenceRow] | None = None) -> None:
    """As the service's start and its ticker: an inbox row for each claimed row.

    The ticker passes the rows it just claimed, since the service finds the
    others' events in the log. A start passes none, and tries every
    unsettled row.
    """
    if rows is None:
        rows = await ok(await world.ledger.unsettled(), world, "unsettled")
    for row in rows:
        accepted = await ok(
            await world.inbox.accept(inbound_for(row.key, row.claimed_at)),
            world,
            "accept",
        )
        if accepted.is_new:
            world.new_accepts[row.key] = world.new_accepts.get(row.key, 0) + 1
            world.runs_end[row.key] = world.elapsed + world.rnd.uniform(60, 12_000)
        world.maybe_kill()


async def settle_ended(world: World) -> list[OccurrenceRow]:
    """Settle each row whose run has ended, and give the rows left open."""
    left: list[OccurrenceRow] = []
    for row in await ok(await world.ledger.unsettled(), world, "unsettled"):
        end = world.runs_end.get(row.key)
        if end is None or world.elapsed < end:
            left.append(row)
            continue
        world.ended.add(row.key)
        world.maybe_kill()
        await ok(
            await world.ledger.move(row.key, "ok", None, utc_text(world.now)),
            world,
            "move",
        )
    return left


def note_implied(world: World, jobs: tuple[ScheduledJob, ...]) -> set[str]:
    """The oracle: what the jobs imply for a tick that was written.

    Gives the keys this tick implies, for the check that the tick wrote
    exactly those.
    """
    added: set[str] = set()
    now = datetime.fromisoformat(utc_text(world.now))
    listed = {found.id for found in jobs}
    for gone in [job_id for job_id in world.frontier if job_id not in listed]:
        del world.frontier[gone]
    for found in jobs:
        if found.id not in world.frontier:
            seen = world.newest_key.get(found.id, now)
            world.frontier[found.id] = max(now, seen)
            continue
        before = world.frontier[found.id]
        for instant in occurrences(found, before, now):
            added.add(occurrence_key(found.id, instant))
            old = world.newest_key.get(found.id, instant)
            world.newest_key[found.id] = max(old, instant)
        world.frontier[found.id] = max(before, now)
    world.implied |= added
    return added


def skip_ahead(world: World, jobs: tuple[ScheduledJob, ...]) -> None:
    """As `job.skip`: you skip one due time after the job's frontier."""
    shown = [found for found in jobs if found.id in world.frontier]
    if not shown or world.rnd.random() >= SKIP_CHANCE:
        return
    found = world.rnd.choice(shown)
    after = world.frontier[found.id]
    ahead = occurrences(found, after, after + timedelta(days=2))
    if ahead:
        instant = world.rnd.choice(ahead[:5])
        world.skips.add((found.id, utc_text(instant)))


async def run_by_hand(
    world: World, jobs: tuple[ScheduledJob, ...], open_: set[str]
) -> None:
    """As `job.run_now`: a row by hand for a job with no run open, then its message."""
    idle = [found for found in jobs if found.id not in open_]
    if not idle or world.rnd.random() >= BY_HAND_CHANCE:
        return
    found = world.rnd.choice(idle)
    row = by_hand_row(found, {}, world.now, world.by_hand)
    await ok(await world.ledger.record_tick([row], {}, ()), world, "by_hand")
    world.by_hand.add(row.key)
    # The ledger names the job from now on, so a job seen again starts no
    # earlier than this row, as it does after a row of the tick.
    due = datetime.fromisoformat(row.due_at)
    world.newest_key[found.id] = max(world.newest_key.get(found.id, due), due)
    open_.add(found.id)
    world.maybe_kill()
    await start_runs(world, [row])


async def one_tick(
    world: World, jobs: tuple[ScheduledJob, ...], planner: Planner
) -> None:
    # A claimed row whose run has not ended, or that has no run yet.
    left = await settle_ended(world)
    open_ = {row.job_id for row in left}
    skip_ahead(world, jobs)
    await run_by_hand(world, jobs, open_)
    horizons = await ok(await world.ledger.horizons(), world, "horizons")
    newest = await ok(await world.ledger.newest_due(), world, "newest_due")
    # The timeline's jobs have the claim check and no wake test.
    plan = planner(jobs, horizons, newest, world.now, open_, {}, world.skips)
    world.maybe_kill()
    await ok(
        await world.ledger.record_tick(plan.rows, plan.horizons, plan.removed),
        world,
        "record_tick",
    )
    implied = note_implied(world, jobs)
    written = {row.key for row in plan.rows}
    if written != implied:
        world.problems.append(
            f"a tick wrote {sorted(written - implied)[:3]} and not"
            f" {sorted(implied - written)[:3]}"
        )
    world.maybe_kill()
    claimed = [row for row in plan.rows if row.state == "running"]
    await start_runs(world, claimed)
    by_job: dict[str, int] = {}
    still_open = await ok(await world.ledger.unsettled(), world, "unsettled")
    for row in still_open:
        by_job[row.job_id] = by_job.get(row.job_id, 0) + 1
    world.problems.extend(f"{j} has {n} open runs" for j, n in by_job.items() if n > 1)


def move_clock(world: World) -> None:
    roll = world.rnd.random()
    if roll < 0.0015:
        gap = timedelta(hours=world.rnd.uniform(0.1, 30))
        world.now += gap
        world.elapsed += gap.total_seconds()
    elif roll < 0.0020:
        world.now -= timedelta(minutes=world.rnd.uniform(1, 90))
    elif roll < 0.0023:
        world.now += timedelta(minutes=world.rnd.uniform(1, 180))
    else:
        world.now += TICK
        world.elapsed += TICK.total_seconds()


async def timeline(seed: int, folder: Path, planner: Planner = tick) -> list[str]:
    rnd = random.Random(seed)
    connection = open_database(folder / f"state-{seed}.db", timeout_s=1)
    assert not isinstance(connection, Failure), connection
    world = World(InMemoryJobLedger(), SqliteInbox(connection, 10_000), rnd, 0.004)
    files = versions(rnd)
    in_force = files[0]
    end = START + timedelta(days=DAYS)
    try:
        while world.now < end and not world.problems:
            move_clock(world)
            if rnd.random() < 0.0005:
                in_force = rnd.choice(files)
            try:
                await one_tick(world, in_force, planner)
            except Killed:
                # The next start: every claimed row gets its inbox row. The
                # start can be killed too, and the one after it does the same.
                with contextlib.suppress(Killed):
                    await start_runs(world)
        world.kill_chance = 0.0
        await start_runs(world)
        world.elapsed += 10**9
        await settle_ended(world)
        await check_the_end(world)
    except Killed:
        pass
    finally:
        connection.close()
    return world.problems


async def check_the_end(world: World) -> None:
    rows = await world.ledger.rows("", 10**9)
    assert not isinstance(rows, Failure)
    keys = [row.key for row in rows]
    if len(keys) != len(set(keys)):
        world.problems.append("a key is in the ledger twice")
    expected = world.implied | world.by_hand
    if set(keys) != expected:
        missing = sorted(expected - set(keys))[:3]
        extra = sorted(set(keys) - expected)[:3]
        world.problems.append(f"rows differ: missing {missing}, extra {extra}")
    for row in rows:
        yours = (row.job_id, row.due_at) in world.skips and row.mode != "by_hand"
        if yours != (row.reason == "you"):
            world.problems.append(f"{row.key} is {row.state} {row.reason}")
        if row.state in ("running", "waiting"):
            world.problems.append(f"{row.key} has no end state")
        if row.mode is not None and world.new_accepts.get(row.key) != 1:
            world.problems.append(
                f"{row.key} was accepted as new"
                f" {world.new_accepts.get(row.key, 0)} times"
            )
    pending = await world.inbox.pending()
    assert not isinstance(pending, Failure)
    claimed = {row.key for row in rows if row.mode is not None}
    if {entry.inbound.native_id for entry in pending} != claimed:
        world.problems.append("the inbox does not hold one row for each claimed row")


@pytest.mark.parametrize("seed", range(20))
def test_every_occurrence_ends_in_one_row(seed: int, tmp_path: Path) -> None:
    assert asyncio.run(timeline(seed, tmp_path)) == []


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(20, 1020))
def test_every_occurrence_ends_in_one_row_on_many_timelines(
    seed: int, tmp_path: Path
) -> None:
    assert asyncio.run(timeline(seed, tmp_path)) == []


def horizon_set_to_now(
    jobs: tuple[ScheduledJob, ...],
    horizons: Mapping[str, str],
    newest: Mapping[str, str],
    now: datetime,
    open_: Set[str],
    check_hashes: Mapping[str, str | None],
    skips: Set[tuple[str, str]],
) -> TickPlan:
    found = tick(jobs, horizons, newest, now, open_, check_hashes, skips)
    return dataclasses.replace(
        found, horizons=dict.fromkeys(found.horizons, utc_text(now))
    )


def collapsed_rows_dropped(
    jobs: tuple[ScheduledJob, ...],
    horizons: Mapping[str, str],
    newest: Mapping[str, str],
    now: datetime,
    open_: Set[str],
    check_hashes: Mapping[str, str | None],
    skips: Set[tuple[str, str]],
) -> TickPlan:
    found = tick(jobs, horizons, newest, now, open_, check_hashes, skips)
    kept = tuple(row for row in found.rows if row.reason != "collapsed")
    return dataclasses.replace(found, rows=kept)


def skips_passed_over(
    jobs: tuple[ScheduledJob, ...],
    horizons: Mapping[str, str],
    newest: Mapping[str, str],
    now: datetime,
    open_: Set[str],
    check_hashes: Mapping[str, str | None],
    skips: Set[tuple[str, str]],
) -> TickPlan:
    return tick(jobs, horizons, newest, now, open_, check_hashes, frozenset())


def runs_by_hand_left_out_of_the_open_jobs(
    jobs: tuple[ScheduledJob, ...],
    horizons: Mapping[str, str],
    newest: Mapping[str, str],
    now: datetime,
    open_: Set[str],
    check_hashes: Mapping[str, str | None],
    skips: Set[tuple[str, str]],
) -> TickPlan:
    # As if the tick read only its own rows to see which jobs run: a due
    # time while a run by hand is open would start a second run.
    return tick(jobs, horizons, newest, now, frozenset(), check_hashes, skips)


@pytest.mark.parametrize(
    "planted",
    [
        horizon_set_to_now,
        collapsed_rows_dropped,
        skips_passed_over,
        runs_by_hand_left_out_of_the_open_jobs,
    ],
)
def test_the_check_finds_each_planted_fault(planted: Planner, tmp_path: Path) -> None:
    found = [bool(asyncio.run(timeline(seed, tmp_path, planted))) for seed in range(20)]
    assert all(found), found
