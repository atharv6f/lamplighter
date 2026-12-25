"""The tools a job's run has, told apart by whether they only read. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.connector_grant import is_connector_name
from lamplighter.ports import ScheduledJob, ToolEntry


@dataclass(frozen=True, slots=True)
class JobRunTools:
    """The names of the tools a job's run may call, each list sorted.

    A call of one of `reading` is counted among what the run read, and a
    call of one of `changing` is among its changes. A tool of an account
    that is not connected now is in both, since which it is isn't known.
    """

    reading: tuple[str, ...]
    changing: tuple[str, ...]


def job_run_tools(job: ScheduledJob, entries: Sequence[ToolEntry]) -> JobRunTools:
    """Give the tools a run of the job has, of `entries`, all there are now.

    Of the accounts' tools it has only those the job names.
    """
    named = set(job.connector_tools)
    classes = {
        entry.spec.name: entry.action_class
        for entry in entries
        if entry.spec.name in named or not is_connector_name(entry.spec.name)
    }
    unknown = named - classes.keys()
    reading = {name for name, each in classes.items() if each == "read"}
    return JobRunTools(
        reading=tuple(sorted(reading | unknown)),
        changing=tuple(sorted((classes.keys() - reading) | unknown)),
    )
