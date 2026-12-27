"""What turning a paused job back on would do, said as facts and as lines. Pure.

Your yes to a resume is a yes to all of it, so the challenge says each
thing that changed around the job since its last run. The last run is the
measure, and not the pause: each run saved what it ran under.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import CLAIMS, ScheduledJob, told_text
from lamplighter.ports import owner_records as records


@dataclass(frozen=True, slots=True)
class LastRun:
    """What a job's newest run ran under.

    `check_hash` and `wake_hash` are what its ledger row kept at the claim:
    the SHA-256 of the check's and the wake test's file, `missing` for a
    file that was not there, None for no such file or a row from before
    rows kept them. `config` is the portable id of the config it ran on.
    """

    check_hash: str | None
    wake_hash: str | None
    config: str | None


def changed_since(
    job: ScheduledJob,
    last: LastRun | None,
    hashes: Mapping[str, str | None],
    in_use: str | None,
) -> tuple[records.MarkedText, ...]:
    """Give a line for each thing around the job that changed since its last run.

    `last` is None for a job that never ran: there is nothing to compare
    with, so only what stops a run now is said. `hashes` holds the hash of
    each check and wake test file now, None for one that is not there.
    `in_use` is the portable id of the config a run would take now, None
    when none is in use. The connectors' tools are
    not said: a server whose tools changed holds back every call until you
    review it, and the job's start refuses and tells you so.
    """
    lines: list[str] = []
    for kind, name, then in _files_of(job, last):
        now = hashes.get(name)
        if now is None:
            lines.append(
                f"Its {kind} {name} is not in the checks folder, so a run is refused."
            )
        elif last is not None and now != then:
            # A file that was not there at the last claim, or a row from
            # before rows kept the hash, counts as changed too.
            lines.append(f"Its {kind} {name} changed since it last ran.")
    if in_use is None:
        lines.append("No version is in use, so a run cannot start.")
    elif last is not None and in_use != last.config:
        lines.append(
            "The version in use changed since it last ran: its settings, rules,"
            " instructions or skills may differ."
        )
    return tuple(marked(line, "harness") for line in lines)


def _files_of(
    job: ScheduledJob, last: LastRun | None
) -> list[tuple[str, str, str | None]]:
    # Each file the job's runs read, with the hash its last run kept.
    files: list[tuple[str, str, str | None]] = []
    if job.check != CLAIMS:
        files.append(("check", job.check, None if last is None else last.check_hash))
    if job.wake_test is not None:
        files.append(
            ("wake test", job.wake_test, None if last is None else last.wake_hash)
        )
    return files


def resume_lines(
    job: ScheduledJob, turned_on: ScheduledJob, facts: records.ResumeFacts
) -> tuple[records.MarkedText, ...]:
    """Give the lines a resume's challenge says, from what the job does to what runs.

    `turned_on` is the job as the resume saves it. The brief is the job's own
    words, marked as the job list marks them.
    """
    brief = marked(told_text(job), "outside" if job.outside else "you")
    lines = [
        marked(f"Turn {job.id} back on. Each run of it does this:", "harness"),
        brief,
    ]
    if job.until is not None and turned_on.until != job.until:
        gone = f"Its last day, {job.until.date}, has passed and goes. It has none then."
        lines.append(marked(gone, "harness"))
    lines.extend(facts.changed)
    if facts.never_ran:
        lines.append(marked("It has not run yet.", "harness"))
    elif not facts.changed:
        lines.append(marked("Nothing around it changed since it last ran.", "harness"))
    if facts.runs_at_once is None:
        lines.append(marked("No missed time runs at once.", "harness"))
    else:
        missed = f"Its time {facts.runs_at_once} was missed and runs at once."
        lines.append(marked(missed, "harness"))
    return tuple(lines)
