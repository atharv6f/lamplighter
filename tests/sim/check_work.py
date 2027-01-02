"""What a stretch's check of your email still has to do at one moment.

None of it shows as a row left open: a message that came and that no look has taken, a
failed look that is made again now, and a finding whose time to tell has come. Each
begins a run at the service's next tick, which may be at this very moment.
"""

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.core.look_result import owed_mail
from lamplighter.core.telling_time import tell_plan
from lamplighter.ports import ScheduledJob, utc_text
from tests.invariants import Saved
from tests.sim.clock import START
from tests.sim.stretch import CHECK_ID, Stretch, scheduled
from tests.store_reading import read_mail_marks


def check_has_work(stretch: Stretch, store: Path, saved: Saved, now: datetime) -> bool:
    """Say whether the check has something to begin at `now`, on the Mac's clock."""
    if stretch.check is None:
        return False
    [check] = [job for job in scheduled(stretch) if job.id == CHECK_ID]
    return (
        _has_new_mail(stretch.check.mail_at_s, store, now)
        or _looks_again(saved, now)
        or _tells_now(check, stretch.zone, saved, now)
    )


def _has_new_mail(mail_at_s: tuple[float, ...], store: Path, now: datetime) -> bool:
    marks = [
        mark for (job, _), mark in read_mail_marks(store).items() if job == CHECK_ID
    ]
    if not marks:
        # No tick has seen the check yet, so its first is still to come.
        return True
    [mark] = marks
    came = [utc_text(START + timedelta(seconds=at_s)) for at_s in mail_at_s]
    came = [at for at in came if at <= utc_text(now)]
    if mark.place is None:
        return any(at >= mark.at for at in came)
    # A place in the made-up mailbox is how many messages had come by then.
    return len(came) > int(mark.place)


def _looks_again(saved: Saved, now: datetime) -> bool:
    rows = [row for row in saved.occurrences if row.job_id == CHECK_ID]
    newest_first = sorted(rows, key=lambda row: row.due_at, reverse=True)
    owed = owed_mail(newest_first, now)
    return owed is not None and owed.again


def _tells_now(check: ScheduledJob, zone: str, saved: Saved, now: datetime) -> bool:
    waiting = [
        found for found in saved.findings if not (found.told_at or found.dropped_at)
    ]
    plan = tell_plan(
        waiting, {check.id: check}, {check.id: saved.findings}, now, ZoneInfo(zone)
    )
    return bool(plan.counted or plan.uncounted or plan.dropped)
