"""Whether a job's reply stays on the Mac instead of being pushed to you. Pure.

A job set to tell only news or a problem keeps a run's reply off the
phone when the run said it found nothing new, left you nothing to do, passed
its check and carries no reason for a second look. A run that never said
how the job went is told, since it may hold either, and so is one that asks
you something or put something aside for your yes. The reply is still
saved, and the app shows it.
"""

from collections.abc import Sequence

from lamplighter.core.job_ending import JobEnding, is_yours_to_do
from lamplighter.core.run_view import RunView
from lamplighter.core.second_look import JobFacts
from lamplighter.ports import JsonObject, job_from_json


def stays_on_the_mac(
    view: RunView,
    job: JobFacts | None,
    looks: Sequence[JsonObject],
    said: JobEnding | None,
) -> bool:
    """Say whether the reply of the open run of `view` goes to the Mac only.

    `job` is the run's job, None for a run that is no job's, `looks` the
    reasons it is worth a second look, and `said` how it said the job
    went. The job is read from its ledger row, as it was when the run was
    claimed.
    """
    if job is None or looks or said is None or said.ending != "nothing_new":
        return False
    asks = said.question is not None or (view.ending is not None and view.ending.asks)
    if is_yours_to_do(said) or asks or view.put_aside:
        return False
    if view.verdict is None or view.verdict.outcome != "pass":
        return False
    return job_from_json(job.row.job_json).telling == "news_or_problem"
