"""The parts the jobs' handlers read, and the wire that gives them.

The jobs live in the run ledger, which the service and the reader both
open, so the jobs are wired in both.
"""

from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import JobLedger


@dataclass(frozen=True)
class JobsParts:
    """What the jobs' handlers read.

    `ledger` holds a row for every time a job was due, and names the job
    each job's session runs.
    """

    ledger: JobLedger


def wire_jobs(sources: WireSources) -> JobsParts:
    """Give the jobs' parts, from the stores the process opened."""
    return JobsParts(ledger=sources.stores.jobs)
