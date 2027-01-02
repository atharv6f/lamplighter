"""The parts the jobs' handlers read."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.core.job_settings import CodeRepos
from lamplighter.ports import (
    ChangeStore,
    FindingStore,
    JobLedger,
    JobStore,
    RolloutLedger,
)


@dataclass(frozen=True)
class JobsParts:
    """What the jobs' handlers read.

    `ledger` holds a row for every time a job was due, and names the job
    each job's session runs. `saved` keeps the jobs. An act changes one
    through the act store, in one transaction with its request. `folder` is
    the store's, which holds the checks folder a job's first look is read
    from. `repos` are the repositories a job may code in. `rollout` says
    which config is in use, the one a job's next run takes. `changes` holds what
    was changed of each job, so its last change can be put back. `findings` holds
    what the checks among them found.
    """

    ledger: JobLedger
    saved: JobStore
    folder: Path
    repos: CodeRepos
    rollout: RolloutLedger
    changes: ChangeStore
    findings: FindingStore
