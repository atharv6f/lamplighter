"""The run ledger's row for a run of a job you start by hand.

It is the job as it is now, due at the second you asked, with a key of
its own form, so it never takes a key the tick could write.
"""

from collections.abc import Mapping, Set
from datetime import datetime, timedelta

from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import JobsFile, OccurrenceRow, ScheduledJob


def by_hand_row(
    job: ScheduledJob,
    jobs: JobsFile,
    check_hashes: Mapping[str, str | None],
    now: datetime,
    taken: Set[str],
) -> OccurrenceRow:
    """Give the row of a run of `job` started by hand at `now`, `running`.

    It is due at the second of `now`, or the next second whose key is not
    in `taken`, the keys the job's rows by hand already have. A key is
    written once, so two runs asked for in one second take two seconds.
    `check_hashes` holds the hash of each check and wake test file the job
    names, as a tick's claim keeps them.
    """
    second = now.replace(microsecond=0)
    facts = facts_of(job, jobs, check_hashes, now)
    row = facts.claimed(second, "by_hand")
    while row.key in taken:
        second += timedelta(seconds=1)
        row = facts.claimed(second, "by_hand")
    return row
