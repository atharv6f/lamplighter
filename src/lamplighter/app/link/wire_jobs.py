"""The wire that gives the jobs' handlers their parts.

The jobs and the run ledger are both in the store, which the service and
the reader both have, so the jobs are wired in both. Only the wiring
imports this file: the job ticker imports the link.
"""

from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteFindingStore,
    SqliteJobStore,
)
from lamplighter.app.job_ticker import code_repos
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.own_parts import WireSources


def wire_jobs(sources: WireSources) -> JobsParts:
    """Give the jobs' parts, from the stores."""
    return JobsParts(
        sources.stores.jobs,
        SqliteJobStore(sources.stores.connection),
        sources.folder,
        code_repos(sources.config),
        sources.rollout,
        SqliteChangeStore(sources.stores.connection),
        SqliteFindingStore(sources.stores.connection),
    )
