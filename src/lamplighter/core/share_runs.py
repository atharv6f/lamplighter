"""One settled occurrence as the share reads it, from its session's log."""

from collections.abc import Sequence

from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.core.rollout_reads import met_a_wall, session_cost
from lamplighter.core.share_report import Checked, ShareRun
from lamplighter.ports import RUN_STARTED, Event, OccurrenceRow

_OUTCOMES = ("pass", "fail", "unknown")


def share_run_of(
    row: OccurrenceRow, events: Sequence[Event], candidate: str
) -> ShareRun | None:
    """Give a settled occurrence as the share reads it, or None if it never ran.

    It is on the candidate when its session's first run took the
    candidate. Its verdict is the last attempt's of the job's own runs:
    a run started by your reply is the job's work, so its cost counts,
    but it is not an attempt at the job, so its verdict does not.
    """
    starts = [event for event in events if event.type == RUN_STARTED]
    if row.session_id is None or not starts:
        return None
    return ShareRun(
        session_id=row.session_id,
        job_id=row.job_id,
        on_candidate=starts[0].payload.get("portable_config_id") == candidate,
        checked=_last_attempt(events, starts),
        micro_dollars=session_cost(events),
        denied=met_a_wall(events),
    )


def _last_attempt(events: Sequence[Event], starts: Sequence[Event]) -> Checked | None:
    job_runs = {
        event.run_id for event in starts if event.payload.get("trigger") == "job"
    }
    verdicts = [
        event
        for event in events
        if event.type == CHECK_VERDICT and event.run_id in job_runs
    ]
    if not verdicts:
        return None
    # A later attempt is a repair of an earlier one; within an attempt,
    # the log's order.
    last = max(verdicts, key=lambda event: (_attempt(event), event.seq)).payload
    outcome, check_hash = last.get("outcome"), last.get("check_hash")
    if outcome not in _OUTCOMES or not isinstance(check_hash, str):
        raise ValueError("a saved check_verdict has no outcome or check hash")
    return Checked(check_hash=check_hash, outcome=outcome)


def _attempt(event: Event) -> int:
    attempt = event.payload.get("attempt")
    return attempt if type(attempt) is int else 0
