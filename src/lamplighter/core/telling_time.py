"""When each thing that a check found is told, from the check as it is now. Pure.

A look only says what it found. The time to tell is worked out again at each tick,
so a change of the check, or of the zone you are in, holds for what already waits.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.job_state import job_state
from lamplighter.ports import SavedFinding, ScheduledJob, Watch

NIGHT_STARTS = time(22)
NIGHT_ENDS = time(7)
# How many findings a day a check that reads what anyone sends tells as they come.
# A mail that is made to look urgent can take one of them, and never all your day.
MOST_A_DAY = 2


@dataclass(slots=True)
class TellPlan:
    """What one tick settles: whose time has come, and what is never told.

    `counted` are those that took one of the day's places, `uncounted` the others.
    """

    counted: list[str] = field(default_factory=list[str])
    uncounted: list[str] = field(default_factory=list[str])
    dropped: list[str] = field(default_factory=list[str])


def tell_plan(
    waiting: Sequence[SavedFinding],
    jobs: Mapping[str, ScheduledJob],
    told: Mapping[str, Sequence[SavedFinding]],
    now: datetime,
    zone: ZoneInfo,
) -> TellPlan:
    """Say which of the waiting findings are told from `now` on, and which never.

    `jobs` are the checks by id, and `told` the newest findings of each check that
    reads what anyone sends, for its count of the day. `zone` is where you are now,
    whatever zone the check was made in.
    """
    plan = TellPlan()
    local = now.astimezone(zone)
    left = {job_id: _places_left(found, local) for job_id, found in told.items()}
    for saved in sorted(waiting, key=_soonest_first):
        job = jobs.get(saved.finding.job_id)
        if saved.due_at is not None or job is None or job.watch is None:
            continue
        if _is_dropped(saved, job.watch):
            plan.dropped.append(saved.finding.id)
        elif job_state(job, now) != "paused" and _is_ready(saved, job.watch, local):
            _take_a_place(saved, job.watch, local, left, plan)
    return plan


def soonest_first(findings: Sequence[SavedFinding]) -> list[SavedFinding]:
    """Give findings in the order you read them in: what you must act on first."""
    return sorted(findings, key=_soonest_first)


def _soonest_first(saved: SavedFinding) -> tuple[bool, str, str, str]:
    found = saved.finding
    return found.by is None, found.by or "", found.found_at, found.id


def _is_dropped(saved: SavedFinding, watch: Watch) -> bool:
    # You took its topic out of the check, so you no longer want to hear it.
    topic = saved.finding.topic
    return topic is not None and topic not in {each.about for each in watch.tells}


def _is_ready(saved: SavedFinding, watch: Watch, now: datetime) -> bool:
    by = _by(saved, now)
    at = _tell_at(saved, watch)
    if at is not None:
        found = datetime.fromisoformat(saved.finding.found_at).astimezone(now.tzinfo)
        moment = _next(at, found)
        if now < moment and not (now < by < moment):
            return False
        if now >= moment and _is_night(at):
            # A time you chose yourself is no surprise at night.
            return True
    if not _is_night(now.time()) or watch.at_night == "anything":
        return True
    return watch.at_night == "due_next_day" and now < by < _end_of_next_day(now)


def _take_a_place(
    saved: SavedFinding,
    watch: Watch,
    now: datetime,
    left: dict[str, int],
    plan: TellPlan,
) -> None:
    finding = saved.finding
    if not watch.is_wide or finding.kind == "trouble" or _of_the_morning(saved, now):
        plan.uncounted.append(finding.id)
    elif left.get(finding.job_id, 0) > 0:
        left[finding.job_id] -= 1
        plan.counted.append(finding.id)
    elif now < _by(saved, now) < _next(NIGHT_ENDS, now):
        # Two that slipped through can't hold up one that is too late by morning.
        plan.uncounted.append(finding.id)


def _of_the_morning(saved: SavedFinding, now: datetime) -> bool:
    # What was left over from before 7 comes in the morning's one message.
    morning = datetime.combine(now.date(), NIGHT_ENDS, now.tzinfo)
    return datetime.fromisoformat(saved.finding.found_at) < morning <= now


def _places_left(found: Sequence[SavedFinding], now: datetime) -> int:
    today = [
        saved
        for saved in found
        if saved.counted
        and saved.due_at is not None
        and datetime.fromisoformat(saved.due_at).astimezone(now.tzinfo).date()
        == now.date()
    ]
    return max(0, MOST_A_DAY - len(today))


def _tell_at(saved: SavedFinding, watch: Watch) -> time | None:
    at = next(
        (each.tell_at for each in watch.tells if each.about == saved.finding.topic),
        None,
    )
    return None if at is None else time.fromisoformat(at)


def _by(saved: SavedFinding, now: datetime) -> datetime:
    # One with no such moment never hurries.
    by = saved.finding.by
    if by is None:
        return datetime.max.replace(tzinfo=now.tzinfo)
    return datetime.fromisoformat(by)


def _is_night(at: time) -> bool:
    return at >= NIGHT_STARTS or at < NIGHT_ENDS


def _next(at: time, after: datetime) -> datetime:
    today = datetime.combine(after.date(), at, after.tzinfo)
    return today if today >= after else today + timedelta(days=1)


def _end_of_next_day(now: datetime) -> datetime:
    # The day that starts at the coming 7 AM, up to its midnight.
    day = _next(NIGHT_ENDS, now).date() + timedelta(days=1)
    return datetime.combine(day, time(), now.tzinfo)
