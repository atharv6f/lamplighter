"""Your jobs changed in the app, for the service table: your acts, and what must stand.

Three runs: a job paused then resumed; a time of a job skipped before it
comes, and a run by hand sent twice; a drafted job saved. Each says what
the app does, what the store holds before the first process, and each
rule the store must keep at the end, whatever the kills.
"""

import asyncio
import dataclasses
import hashlib
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters import FileLedger
from lamplighter.adapters.script_check import measured_path, write_measured
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.job_drafts import (
    StoredDraft,
    draft_checks,
    read_drafts,
    write_draft,
)
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.app.link.drafts_shown import is_saved
from lamplighter.app.planted_cases import planted_folder
from lamplighter.ports import (
    Failure,
    JobLimits,
    JobsFile,
    OccurrenceRow,
    read_jobs_file,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import OwnerLink
from tests.ledger_kit import planted
from tests.service_table.scripted_jobs import (
    JobAct,
    JobsInApp,
    given,
    kept,
    read_or_none,
)

# Late in the day, so no run of it comes while the world is at work.
LATE_JOB = (
    'v = 1\nzone = "UTC"\n[[jobs]]\nid = "notes"\ntimes = ["23:00"]\n'
    'brief = "Read my made-up notes."\n'
)
# About 25 minutes after the world's start: each restart moves the clock
# 11 minutes, so the two a second kill makes before your skip still leave
# it ahead. Not later, as each tick until then is a point to kill at.
SKIPPED_AT = "2026-11-26T08:00:00.000Z"
SKIPPED_JOB = (
    'v = 1\nzone = "UTC"\n[[jobs]]\nid = "notes"\ntimes = ["08:00"]\n'
    'brief = "Read my made-up notes."\n'
)
RUN_NOW = "run-notes-now"
DRAFT_ID = "made-up-draft"
CHECK = "tidy-desk-ok"
SCRIPT = b"#!/bin/bash\n# strength: verifies\ntest -s desk.txt\n"
DRAFTED = (
    'v = 1\nzone = "UTC"\n[[jobs]]\nid = "tidy-desk"\ntimes = ["23:00"]\n'
    f'brief = "Tidy the made-up desk."\nchannel = "mac"\ncheck = "{CHECK}"\n'
)


@dataclass(frozen=True, slots=True)
class JobsAtEnd:
    """What the checkers read once a run has ended: the store, and you in the app."""

    store: Path
    limits: JobLimits
    you: JobsInApp
    rows: tuple[OccurrenceRow, ...]


@dataclass(frozen=True, slots=True)
class AppJobs:
    """Your jobs changed in the app: your acts, and each rule broken at the end.

    With `draft_waiting`, a drafted job waits in the store before the first
    process, as `put_draft` leaves it.
    """

    you: Callable[[], JobsInApp]
    wrong: Callable[[JobsAtEnd], list[str]]
    draft_waiting: bool = False


async def _job_hash(connection: OwnerLink) -> JsonObject | None:
    # The job as the app shows it now, with the hash you saw it by.
    found = await read_or_none(connection, "job.get", {"job": "notes"})
    if found is None:
        return None
    job = cast(dict[str, Any], found["job"])
    return {"job": "notes", "job_hash": job["job_hash"]}


def paused_and_resumed() -> JobsInApp:
    """You pause a job, then resume it with the hash the app shows."""
    return JobsInApp(
        (
            JobAct("job.pause", "pause-notes", given({"job": "notes"})),
            JobAct("job.resume", "resume-notes", kept(_job_hash)),
        )
    )


def skipped_and_run_by_hand() -> JobsInApp:
    """You skip the job's next time, then press Run now, and the app sends it twice."""
    run_now = JobAct("job.run_now", RUN_NOW, given({"job": "notes"}))
    return JobsInApp(
        (
            JobAct("job.skip", "skip-notes", given({"job": "notes", "at": SKIPPED_AT})),
            run_now,
            run_now,
        )
    )


def draft_saved() -> JobsInApp:
    """You save the draft the jobs page shows, with the hash it showed."""
    return JobsInApp((JobAct("job.save", "save-draft", kept(_draft_hash)),))


async def _draft_hash(connection: OwnerLink) -> JsonObject | None:
    # The first draft as the jobs page shows it now.
    found = await read_or_none(connection, "job.list", {})
    if found is None:
        return None
    drafts = cast(list[dict[str, Any]], found["drafts"])
    return {"draft": DRAFT_ID, "draft_hash": drafts[0]["draft_hash"]}


def put_draft(store: Path, book: Path, limits: JobLimits) -> None:
    """Write a draft of a new job whose check was tried, as `job.draft` leaves one.

    Its check's planted case was measured, and the measure's row is in
    the bench's book at `book`.
    """
    found = read_jobs_file(DRAFTED.encode(), limits)
    assert isinstance(found, JobsFile), found
    checks = draft_checks(store, DRAFT_ID)
    checks.mkdir(parents=True)
    (checks / f"{CHECK}.sh").write_bytes(SCRIPT)
    (planted_folder(checks, CHECK) / "a-case").mkdir(parents=True)
    row = planted()
    body = dataclasses.replace(
        row.body, check=CHECK, check_hash=hashlib.sha256(SCRIPT).hexdigest()
    )
    row = dataclasses.replace(row, body=body)
    book.parent.mkdir(parents=True, exist_ok=True)
    assert asyncio.run(FileLedger(book).append(row)) is None
    write_measured(measured_path(checks, CHECK), body, row.row_id)
    draft = StoredDraft(
        DRAFT_ID, "2026-11-26T07:30:00.000Z", found.jobs[0], "UTC", None, CHECK
    )
    write_draft(store, draft)


def _instant(at: str) -> datetime:
    return datetime.fromisoformat(at)


def _in_force(store: Path, limits: JobLimits) -> JobsFile | str:
    found = read_jobs_file((store / JOBS_FILE).read_bytes(), limits)
    return found.message if isinstance(found, Failure) else found


def _requests(store: Path, call: str) -> list[str]:
    # The request id of each act of `call` the link saved.
    path = (store / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT request_id FROM act_requests WHERE call = ?", (call,)
        ).fetchall()
    finally:
        connection.close()
    return sorted(row[0] for row in rows)


def paused_and_resumed_wrong(end: JobsAtEnd) -> list[str]:
    """The job is on again, and each act was saved once."""
    store = end.store
    in_force = _in_force(store, end.limits)
    if isinstance(in_force, str):
        return [f"the jobs file does not read: {in_force}"]
    (job,) = in_force.jobs
    wrong = [] if job.enabled and job.paused_at is None else [f"the job is {job}"]
    for call, request in (("job.pause", "pause-notes"), ("job.resume", "resume-notes")):
        if _requests(store, call) != [request]:
            wrong.append(f"{call} saved as {_requests(store, call)}")
    return wrong


def skipped_and_run_by_hand_wrong(end: JobsAtEnd) -> list[str]:
    """The time you skipped never ran, and your press ran the job once.

    Both sends of Run now were answered with the same run by hand.
    """
    wrong: list[str] = []
    rows = end.rows
    skipped = [row for row in rows if _instant(row.due_at) == _instant(SKIPPED_AT)]
    if [(row.state, row.reason) for row in skipped] != [("skipped", "you")]:
        wrong.append(f"the time you skipped is {skipped}")
    by_hand = [row for row in rows if row.key.endswith("#by_hand")]
    if [row.state for row in by_hand] != ["ok"]:
        wrong.append(f"the runs by hand are {by_hand}")
    first, second = (end.you.results.get(place) for place in (1, 2))
    if first is not None and second is not None and first != second:
        wrong.append(f"Run now sent twice gave {first} then {second}")
    return wrong


def draft_saved_wrong(end: JobsAtEnd) -> list[str]:
    """The drafted job is in force, its check moved in, and its draft shown as saved.

    The save keeps the draft, for a repeat of the save after a kill to
    read, so the jobs page leaves it out once its job is in force.
    """
    store = end.store
    in_force = _in_force(store, end.limits)
    if isinstance(in_force, str):
        return [f"the jobs file does not read: {in_force}"]
    wrong: list[str] = []
    if [(job.id, job.check) for job in in_force.jobs] != [("tidy-desk", CHECK)]:
        wrong.append(f"the jobs in force are {in_force.jobs}")
    if (store / CHECKS_FOLDER / f"{CHECK}.sh").read_bytes() != SCRIPT:
        wrong.append("the check was not moved in whole")
    if any(not is_saved(draft, in_force) for draft in read_drafts(store)):
        wrong.append(f"a draft is still shown: {read_drafts(store)}")
    if _requests(store, "job.save") != ["save-draft"]:
        wrong.append(f"job.save saved as {_requests(store, 'job.save')}")
    return wrong


PAUSED_AND_RESUMED = AppJobs(paused_and_resumed, paused_and_resumed_wrong)
SKIPPED_AND_RUN_BY_HAND = AppJobs(
    skipped_and_run_by_hand, skipped_and_run_by_hand_wrong
)
DRAFT_SAVED = AppJobs(draft_saved, draft_saved_wrong, draft_waiting=True)
