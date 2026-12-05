"""The `soak` session's rules, judged from what it played, the store and the Mac's logs.

Each rule's number is written down whether or not it meets its bound. The
checker's own rules, messages lost among them, are judged apart.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.app.ticker import TICK_S
from lamplighter.ports import ScheduledJob
from scripts.trial.pmset_log import PowerLine
from scripts.trial.restarts import Restart
from scripts.trial.sessions.soak import Played
from scripts.trial.soak_bounds import Judged, log_files, memory, open_files, store
from scripts.trial.soak_plan import JOB_ID
from scripts.trial.soak_rules import (
    CLAIMED_WITHIN,
    actions_twice,
    hosted_calls,
    job_times,
    missed_runs,
)
from tests.invariants import Saved
from tests.job_oracle import due_times

# The service reads the jobs file on its first tick, and a job first seen
# gets its times from then, so the times judged start two ticks after the
# trial came up. A time past that is one the job must have.
FIRST_TICKS = timedelta(seconds=2 * TICK_S)
# A time is judged only once its run had a tick and the claim's 60 seconds
# before the trial stopped.
LAST_TICK = timedelta(seconds=TICK_S) + CLAIMED_WITHIN


@dataclass(frozen=True, slots=True)
class Soaked:
    """What the rules read: the store, what was played, and the Mac's logs.

    `up_at` is the start of the trial's first process, and `stopped_at` the
    moment it was stopped. `log` is the job's log in the work folder, and
    `logs` the service's log folder. `on_mac` names the models whose
    profile stays on the Mac. `power` holds the sleeps and wakes since the
    soak began.
    """

    saved: Saved
    played: Played
    job: ScheduledJob
    began: datetime
    up_at: datetime
    stopped_at: datetime
    log: str
    logs: Path
    on_mac: Collection[str]
    power: Sequence[PowerLine]


def soak_rules(soaked: Soaked) -> list[Judged]:
    """Judge every rule of the soak but the checker's."""
    saved, played = soaked.saved, soaked.played
    rows = saved.occurrences
    after = soaked.up_at + FIRST_TICKS
    upto = soaked.stopped_at - LAST_TICK
    due = due_times(soaked.job, "UTC", after, upto)
    away = away_spans(soaked.power, played.restarts, soaked.stopped_at)
    return [
        *actions_twice(saved.effects, rows, JOB_ID, soaked.log),
        job_times(rows, soaked.job, after, upto),
        *missed_runs(rows, JOB_ID, due, away),
        memory(played.samples),
        open_files(played.samples),
        *log_files(soaked.logs),
        store(played.samples),
        hosted_calls(saved.events, soaked.on_mac, soaked.began),
    ]


def away_spans(
    power: Sequence[PowerLine], restarts: Sequence[Restart], end: datetime
) -> list[tuple[datetime, datetime]]:
    """Give each span the Mac slept or the service was down.

    A sleep lasts from its line to the next full wake: a dark wake runs
    only macOS's own upkeep, and the Mac goes back to sleep after it. A
    sleep with no wake after it lasts to `end`. A kill's span lasts to the
    new process's start, or is only its moment when no start was read,
    which its own rule fails.
    """
    spans: list[tuple[datetime, datetime]] = []
    asleep: datetime | None = None
    for line in power:
        if line.kind == "Sleep" and asleep is None:
            asleep = line.at
        elif line.kind == "Wake" and asleep is not None:
            spans.append((asleep, line.at))
            asleep = None
    if asleep is not None:
        spans.append((asleep, end))
    spans += [(r.at, r.started_at or r.at) for r in restarts]
    return spans
