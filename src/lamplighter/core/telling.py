"""Whether a job's reply stays on the Mac instead of being pushed to you. Pure.

A job set to tell only news or a problem keeps a run's reply off the
phone when the run passed, carries no reason for a second look, and its
job has no first look. A job with a first look runs only when something
is new, so each of its runs is news. The reply is still saved, and the
app shows it.
"""

from collections.abc import Sequence

from lamplighter.core.run_view import RunView
from lamplighter.core.second_look import JobFacts
from lamplighter.ports import JsonObject, job_from_json


def stays_on_the_mac(
    view: RunView, job: JobFacts | None, looks: Sequence[JsonObject]
) -> bool:
    """Say whether the reply of the open run of `view` goes to the Mac only.

    `job` is the run's job, None for a run that is no job's, and `looks`
    the reasons it is worth a second look. The job is read from its
    ledger row, as it was when the run was claimed.
    """
    if job is None or looks:
        return False
    if view.verdict is None or view.verdict.outcome != "pass":
        return False
    scheduled, _ = job_from_json(job.row.job_json)
    first_look = scheduled.wake_test is not None or bool(scheduled.wake_on_change)
    return scheduled.telling == "news_or_problem" and not first_look
