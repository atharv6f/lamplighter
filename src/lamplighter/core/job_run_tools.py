"""The tools a job's run has, told apart by whether they only read. Pure."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.accounts import is_connector_name
from lamplighter.core.artifact_tools import SAVING_ARTIFACT_TOOLS
from lamplighter.core.job_ending import END_JOB
from lamplighter.core.look_ending import END_LOOK
from lamplighter.core.memory_tools import FORGET, REMEMBER
from lamplighter.core.skill_loads import LOAD_SKILL
from lamplighter.ports import ScheduledJob, ToolEntry, ToolSpec

# They need no yes, as a read doesn't, but look nothing up for the job. A check
# is not told of their calls: it would take a run that saved a fact, and whose
# every look failed, for one that found what it was asked about.
LOOKS_NOTHING_UP = SAVING_ARTIFACT_TOOLS | {
    END_JOB,
    END_LOOK,
    FORGET,
    LOAD_SKILL,
    REMEMBER,
}


@dataclass(frozen=True, slots=True)
class JobRunTools:
    """The tools of a job's run that its check is told of, by name, in order of name.

    A call of one of `reading` is counted among what the run read, and a
    call of one of `changing`, each with the names of the arguments it
    takes, is among its changes. A tool of an account that is not connected
    now is in both, since which it is isn't known, and takes none that is
    known.
    """

    reading: tuple[str, ...]
    changing: Mapping[str, tuple[str, ...]]


def job_run_tools(job: ScheduledJob, entries: Sequence[ToolEntry]) -> JobRunTools:
    """Give the tools a run of the job has, of `entries`, all there are now.

    Of the accounts' tools it has only those the job names. The ones that
    look nothing up are left out.
    """
    named = set(job.connector_tools)
    has = {
        entry.spec.name: entry
        for entry in entries
        if entry.spec.name in named
        or not (
            is_connector_name(entry.spec.name) or entry.spec.name in LOOKS_NOTHING_UP
        )
    }
    unknown = named - has.keys()
    reading = {name for name, entry in has.items() if entry.action_class == "read"}
    return JobRunTools(
        reading=tuple(sorted(reading | unknown)),
        changing={
            name: _takes(has[name].spec) if name in has else ()
            for name in sorted((has.keys() - reading) | unknown)
        },
    )


def _takes(spec: ToolSpec) -> tuple[str, ...]:
    properties = spec.arguments_schema.get("properties")
    return tuple(properties) if isinstance(properties, dict) else ()
