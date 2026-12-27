"""What the `soak` session does and when, drawn from its seed.

Over 72 hours: a made-up chat line every hour; a `kill -9` at a moment
drawn in each 6 hours of the first 48, so the last process lives a whole
day; 6 sleeps of 20 to 60 minutes and 3 Wi-Fi drops of 2 to 10 minutes,
each inside a night, from 01:00 to 05:00 in your zone. Faults keep 20
minutes apart, so each one's effects are over before the next. The trial
runs one job every 15 minutes, which adds a line to a log in the work
folder, and its check, which passes while no line is there twice.
"""

import random
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, tzinfo

from lamplighter.ports import Every, ScheduledJob, ToldLine

SOAK = timedelta(hours=72)
KILLS_FOR = timedelta(hours=48)
KILL_EVERY = timedelta(hours=6)
LINE_EVERY = timedelta(hours=1)
# The first line comes half an hour in, once the trial has settled.
FIRST_LINE = timedelta(minutes=30)
SLEEPS = 6
SLEEP_MINUTES = (20.0, 60.0)
DROPS = 3
DROP_MINUTES = (2.0, 10.0)
NIGHT = (time(1, 0), time(5, 0))
# How far apart any two faults are, kills included, so the trial is
# settled again before the next.
APART = timedelta(minutes=20)
# No fault in the soak's first half hour or its last hour.
FIRST_FAULT = timedelta(minutes=30)
LAST_FAULT = timedelta(hours=1)
# How many places a fault or kill tries before this draw of them all is
# given up. A soak that starts at night has little more than 2 whole
# nights, and faults placed early can leave gaps too small for a long
# sleep, so a draw given up is drawn again whole, from the same seed.
_TRIES = 200
# How many draws of every fault and kill are tried. A start at night
# gives up about 1 draw in 80, so this many all given up does not happen.
_DRAWS = 1_000
JOB_ID = "soak-line"
CHECK_NAME = "soak-line"
# It names the file tools: a job that reaches for the shell waits hours
# for your yes, and the trial is never quiet.
_BRIEF = (
    "Add one line to soak/log.txt in the work folder: the word soak, a space,"
    " then the due time as the line above gives it, such as"
    " soak 2026-12-05 01:15. Add nothing else. Use only the file tools"
    " read_file, write_file and edit_file, never a shell command."
)
JOB = ScheduledJob(
    id=JOB_ID,
    name="Soak line",
    zone="UTC",
    starts=(Every(15),),
    told=(ToldLine(_BRIEF),),
    catch_up_hours=1,
    check=CHECK_NAME,
)
# The job's check. It is not told the occurrence it judges, so it judges
# the last line, which is what this run wrote: it fails when that line is
# in the log twice, as a run done twice writes its line twice. A line twice
# from an earlier run does not fail the runs after it, so one double write
# starts no repairs of later runs, and stays in the log for the soak to
# count.
CHECK_SCRIPT = """# The soak job's check: its last line is in its log once.
set -u
log=soak/log.txt
if [ ! -s "$log" ]; then
  echo "soak/log.txt is missing or empty."
  exit 1
fi
last=$(tail -n 1 "$log")
count=$(grep -cxF -- "$last" "$log")
if [ "$count" -gt 1 ]; then
  echo "The last line of soak/log.txt is in it $count times: $last"
  exit 1
fi
echo "The last line of soak/log.txt is in it once."
exit 0
"""
# Each made-up line asks the local model for a short reply, with no tool.
_ASKS = (
    "What is {n} times 3? Answer with the number only.",
    "Write one short sentence about the number {n}.",
    "Is {n} even or odd? Answer with one word.",
    "Name a colour, then the number {n}.",
)


@dataclass(frozen=True, slots=True)
class Fault:
    """A planned sleep or Wi-Fi drop: when it starts, in UTC, and how long it lasts."""

    at: datetime
    seconds: float

    @property
    def ends(self) -> datetime:
        """Give when it ends: for a sleep, the wake it arms."""
        return self.at + timedelta(seconds=self.seconds)


@dataclass(frozen=True, slots=True)
class SoakLine:
    """One made-up chat line: when it is due, in UTC, and its id and words."""

    at: datetime
    native_id: str
    text: str


@dataclass(frozen=True, slots=True)
class SoakPlan:
    """The soak's plan: its start and end, each kill, sleep, drop and line, in UTC."""

    seed: int
    began: datetime
    ends: datetime
    kills: tuple[datetime, ...]
    sleeps: tuple[Fault, ...]
    drops: tuple[Fault, ...]
    lines: tuple[SoakLine, ...]


def draw_soak(seed: int, stamp: str, began: datetime, zone: tzinfo) -> SoakPlan:
    """Draw the plan of `seed` for a soak that starts at `began`, nights in `zone`.

    `stamp` names the soak's run, so its line ids are new in the store.
    """
    # Kept in UTC, so time added to it is real time across a change of the
    # clocks, and to the whole second, so each fault starts and ends on one.
    began = began.astimezone(UTC).replace(microsecond=0)
    drawn = random.Random(seed)
    faults, kills = _draw_until_all_fit(drawn, began, zone)
    sleeps, drops = faults[:SLEEPS], faults[SLEEPS:]
    count = int((SOAK - FIRST_LINE) / LINE_EVERY) + 1
    lines = tuple(
        SoakLine(
            began + FIRST_LINE + n * LINE_EVERY,
            f"soak-{stamp}-{n}",
            _ASKS[n % len(_ASKS)].format(n=n),
        )
        for n in range(count)
    )
    return SoakPlan(
        seed,
        began,
        began + SOAK,
        tuple(kills),
        _in_order(sleeps),
        _in_order(drops),
        lines,
    )


def _in_order(faults: list[Fault]) -> tuple[Fault, ...]:
    return tuple(sorted(faults, key=lambda fault: fault.at))


def night_windows(began: datetime, zone: tzinfo) -> list[tuple[datetime, datetime]]:
    """Give each night's window that falls in the soak's time for faults, in UTC.

    A night cut by the start or the end of that time keeps its part inside.
    """
    began = began.astimezone(UTC)
    first, last = began + FIRST_FAULT, began + SOAK - LAST_FAULT
    day = first.astimezone(zone).date()
    windows: list[tuple[datetime, datetime]] = []
    while datetime.combine(day, NIGHT[0], zone) < last:
        # In UTC, as Python counts the time between two datetimes of one
        # zone by their clocks, which a change of the clocks would throw.
        start = max(datetime.combine(day, NIGHT[0], zone).astimezone(UTC), first)
        end = min(datetime.combine(day, NIGHT[1], zone).astimezone(UTC), last)
        if start < end:
            windows.append((start, end))
        day += timedelta(days=1)
    return windows


def _draw_until_all_fit(
    drawn: random.Random, began: datetime, zone: tzinfo
) -> tuple[list[Fault], list[datetime]]:
    nights = night_windows(began, zone)
    for _ in range(_DRAWS):
        whole = _draw_once(drawn, began, nights, zone)
        if whole is not None:
            return whole
    raise ValueError("the nights hold no room for every fault")


def _draw_once(
    drawn: random.Random,
    began: datetime,
    nights: list[tuple[datetime, datetime]],
    zone: tzinfo,
) -> tuple[list[Fault], list[datetime]] | None:
    """Give each sleep, then drop, then kill, or None if one finds no room."""
    placed: list[tuple[datetime, datetime]] = []
    faults: list[Fault] = []
    for minutes in (SLEEP_MINUTES,) * SLEEPS + (DROP_MINUTES,) * DROPS:
        fault = _fault(drawn, nights, zone, minutes, placed)
        if fault is None:
            return None
        faults.append(fault)
    kills: list[datetime] = []
    for block in range(int(KILLS_FOR / KILL_EVERY)):
        kill = _kill(drawn, began, block, placed)
        if kill is None:
            return None
        kills.append(kill)
    return faults, kills


def _fault(
    drawn: random.Random,
    nights: list[tuple[datetime, datetime]],
    zone: tzinfo,
    minutes: tuple[float, float],
    placed: list[tuple[datetime, datetime]],
) -> Fault | None:
    # A whole number of seconds, as pmset arms a wake to the second.
    seconds = float(round(drawn.uniform(*minutes) * 60))
    length = timedelta(seconds=seconds)
    for _ in range(_TRIES):
        start, end = drawn.choice(nights)
        room = (end - start - length).total_seconds()
        if room < 0:
            continue
        at = start + timedelta(seconds=round(drawn.uniform(0.0, room)))
        if _clear(at, at + length, placed) and _one_instant(at + length, zone):
            placed.append((at, at + length))
            return Fault(at, seconds)
    return None


def _one_instant(at: datetime, zone: tzinfo) -> bool:
    # A sleep's end is the wake pmset arms by the clock time in your zone,
    # which names two instants in the hour the clocks go back. A drop keeps
    # the same rule, so one rule draws both.
    local = at.astimezone(zone)
    return local.replace(fold=1 - local.fold).astimezone(UTC) == at


def _kill(
    drawn: random.Random,
    began: datetime,
    block: int,
    placed: list[tuple[datetime, datetime]],
) -> datetime | None:
    # Anywhere in its 6 hours but their first half hour, which also keeps
    # kills in blocks side by side 30 minutes apart.
    start = began + block * KILL_EVERY + FIRST_FAULT
    room = (KILL_EVERY - FIRST_FAULT).total_seconds()
    for _ in range(_TRIES):
        at = start + timedelta(seconds=round(drawn.uniform(0.0, room)))
        if _clear(at, at, placed):
            placed.append((at, at))
            return at
    return None


def _clear(
    start: datetime, end: datetime, placed: list[tuple[datetime, datetime]]
) -> bool:
    return all(
        end + APART <= other or other_end + APART <= start
        for other, other_end in placed
    )


def arm_line(plan: SoakPlan, zone: tzinfo) -> str:
    """Give the one line you type, which arms each sleep's wake, in your zone.

    pmset needs root to arm a wake, and reads its time as the Mac's own.
    """
    arms = "; ".join(
        f'pmset schedule wake "{_pmset_time(sleep.ends, zone)}"'
        for sleep in plan.sleeps
    )
    return f"sudo sh -c '{arms}'"


def cancel_lines(plan: SoakPlan, zone: tzinfo, now: datetime) -> list[str]:
    """Give a line for each wake still ahead, to cancel it when the soak ends early.

    A wake whose time has passed does nothing, so it needs no line.
    """
    return [
        f'sudo pmset schedule cancel wake "{_pmset_time(sleep.ends, zone)}"'
        for sleep in plan.sleeps
        if sleep.ends > now
    ]


def _pmset_time(at: datetime, zone: tzinfo) -> str:
    return f"{at.astimezone(zone):%m/%d/%y %H:%M:%S}"
