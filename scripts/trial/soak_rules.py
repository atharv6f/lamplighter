"""The soak's rules read from the trial's store: its actions, job times and model calls.

Each gives its number whether or not it meets its bound. A rule's details
hold times, keys and session ids only, never a message's text or a tool's
arguments.
"""

import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime, timedelta

from lamplighter.ports import Action, Effect, Event, OccurrenceRow, ScheduledJob
from scripts.trial.soak_bounds import Judged
from tests.job_oracle import due_times

LOG = "soak/log.txt"
# The line the soak's job adds: the word soak and the due time as the run
# is shown it, in the jobs file's zone, UTC, which a model may copy too.
_LINE = re.compile(r"soak (\d{4}-\d\d-\d\d \d\d:\d\d)( UTC)?")
_FILE_WRITERS = ("write_file", "edit_file")
_SHELL = "shell"
# A shell command's target is the whole work folder, so whether it writes
# the log is read from its text: it names the log, and has a sign of a
# write anywhere in it. One that only reads the log, with cat, tail or
# grep, is no write, so reads in the chain cannot hide a line applied
# twice. A sign may belong to another file in the same command: such a
# write too many can only let a line through, never fail a good one.
_SHELL_LOG = "log.txt"
_SHELL_WRITES = (">", "tee", "cp ", "mv ", "sed ", "dd ", "write")
# How long after its time a job's run may be claimed and still be on time.
CLAIMED_WITHIN = timedelta(seconds=60)
_MODEL_CALLS = ("model_request", "compaction_request")


def instant(text: str) -> datetime:
    """Read a time the store saved, such as 2026-12-05T01:15:00.000Z, as UTC."""
    return datetime.fromisoformat(text).astimezone(UTC)


def lines_by_time(text: str) -> tuple[Counter[datetime], int]:
    """Count the log's lines by the due time each names, and those that name none."""
    named: Counter[datetime] = Counter()
    unnamed = 0
    for line in text.splitlines():
        found = _LINE.fullmatch(line.strip())
        if found is not None:
            due = datetime.strptime(found.group(1), "%Y-%m-%d %H:%M")
            named[due.replace(tzinfo=UTC)] += 1
        elif line.strip():
            unnamed += 1
    return named, unnamed


def writes_by_session(effects: Sequence[Effect]) -> Counter[str]:
    """Count each session's tool calls that wrote the log, or may have.

    A call is counted once however many times it ran, by its reply and
    place in it, so a call the harness ran twice is one write. A call
    counts once it began, whatever its result says: a write cut off by a
    kill saves an error, and so does a shell line that wrote and then
    exited with another code. The ledger's target of a file tool is its
    path below the work folder, however the model wrote it.
    """
    calls = {
        (e.action.session_id, e.action.reply_seq, e.action.call_index)
        for e in effects
        if _writes_log(e.action)
    }
    return Counter(session_id for session_id, _, _ in calls)


def _writes_log(action: Action) -> bool:
    if action.tool in _FILE_WRITERS:
        return action.target == LOG
    command = action.args.get("command")
    return (
        action.tool == _SHELL
        and isinstance(command, str)
        and _SHELL_LOG in command
        and any(sign in command for sign in _SHELL_WRITES)
    )


def actions_twice(
    effects: Sequence[Effect], rows: Sequence[OccurrenceRow], job_id: str, log: str
) -> list[Judged]:
    """Each time's lines in the log are at most the writes of the log in its chain.

    A line more than its writes was applied twice. A time with no row of
    the job has no chain, so no write. The session of each is given, for
    its runs to be read, since a model that put the line in twice in one
    write shows here as well. Lines that name no time are counted apart.
    """
    named, unnamed = lines_by_time(log)
    by_time = {instant(row.due_at): row for row in rows if row.job_id == job_id}
    writes = writes_by_session(effects)
    over: list[str] = []
    for due, count in sorted(named.items()):
        row = by_time.get(due)
        session = row.session_id if row is not None else None
        wrote = writes[session] if session is not None else 0
        if count > wrote:
            lines = f"{due:%Y-%m-%d %H:%M}: {count} lines, {wrote} writes"
            over.append(f"{lines}, session {session}")
    return [
        Judged("actions twice", len(over), 0, not over, details=tuple(over)),
        Judged("log lines that name no time", unnamed, None, True),
    ]


def job_times(
    rows: Sequence[OccurrenceRow], job: ScheduledJob, after: datetime, upto: datetime
) -> Judged:
    """Each time of the job, by the oracle, has one row, and no other time has one.

    The times are those after `after` up to `upto`, in UTC, the zone of the
    soak's jobs file, and only rows of those bounds are counted. `upto` must
    end a tick and the claim's 60 seconds before the trial stopped, or a
    last time not yet reached shows as one with no row. The number is how
    many times have their one row.
    """
    due = due_times(job, "UTC", after, upto)
    counted = Counter(
        instant(row.due_at)
        for row in rows
        if row.job_id == job.id and after < instant(row.due_at) <= upto
    )
    details = [
        f"{t:%Y-%m-%d %H:%M} has {counted[t]} rows" for t in due if counted[t] != 1
    ]
    details += [
        f"{t:%Y-%m-%d %H:%M} has a row and was no time of the job"
        for t in sorted(set(counted) - set(due))
    ]
    once = sum(1 for t in due if counted[t] == 1)
    return Judged("job times", once, len(due), not details, details=tuple(details))


def missed_runs(
    rows: Sequence[OccurrenceRow],
    job_id: str,
    due: Sequence[datetime],
    away: Collection[tuple[datetime, datetime]],
) -> list[Judged]:
    """No time while the Mac was awake and the service up had its run claimed late.

    `due` holds the job's times, and only rows of `job_id` are read. `away`
    holds each span the Mac slept or the service was down. A time in
    one, or in the 60 seconds after, is counted apart, and so is a time
    skipped as `overlap` because the run before was still open. Any other
    time is missed when it has no row, a row skipped, or a claim more than
    60 seconds after it.
    """
    by_time = {instant(row.due_at): row for row in rows if row.job_id == job_id}
    in_away = [t for t in due if _in_away(t, away)]
    awake = [t for t in due if not _in_away(t, away)]
    overlapped = [t for t in awake if _overlapped(by_time.get(t))]
    missed = [
        f"{t:%Y-%m-%d %H:%M}: {_late(t, by_time.get(t))}"
        for t in awake
        if not _overlapped(by_time.get(t)) and _late(t, by_time.get(t))
    ]
    return [
        Judged("missed runs", len(missed), 0, not missed, details=tuple(missed)),
        Judged("job times asleep or down", len(in_away), None, True),
        Judged("job times skipped for overlap", len(overlapped), None, True),
    ]


def _in_away(t: datetime, away: Collection[tuple[datetime, datetime]]) -> bool:
    return any(start <= t <= end + CLAIMED_WITHIN for start, end in away)


def _overlapped(row: OccurrenceRow | None) -> bool:
    return row is not None and row.state == "skipped" and row.reason == "overlap"


def _late(t: datetime, row: OccurrenceRow | None) -> str:
    # Why the run of time `t` was not claimed on time, or "" when it was.
    if row is None:
        return "no row"
    if row.state == "skipped":
        return f"skipped as {row.reason}"
    claimed = instant(row.claimed_at) - t
    if claimed > CLAIMED_WITHIN:
        return f"claimed {claimed.total_seconds():.0f} seconds late"
    return ""


def hosted_calls(
    events: Mapping[str, Sequence[Event]], on_mac: Collection[str], since: datetime
) -> Judged:
    """No call to a model since the soak began named a model off the Mac.

    `on_mac` names the models whose profile stays on the Mac. A model with
    no such profile counts as off it, so a name the settings no longer hold
    is not missed. The store may hold runs from before the soak, under
    other settings, so only calls saved at or after `since` count. A
    request to shorten the context is a call to a model too.
    """
    called = [
        session_id
        for session_id, session in sorted(events.items())
        for event in session
        if event.type in _MODEL_CALLS
        and instant(event.at) >= since
        and event.payload.get("model_name") not in on_mac
    ]
    details = tuple(f"session {s}: {n} calls" for s, n in Counter(called).items())
    return Judged("hosted calls", len(called), 0, not called, details=details)
