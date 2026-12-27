"""What a run of a job is told of the job's past, put together from what is saved.

A job's runs share no chat, so each starts knowing only its brief. Code reads
where the job stands, what its last runs did, the question that still waits
for you, and what you wrote in the chats of those runs. The model never has
to look for it.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from lamplighter.core.asking import SKIPPED
from lamplighter.core.job_ending import JobEnding, JobQuestion
from lamplighter.core.job_question import open_question, question_of
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_runs import job_of
from lamplighter.core.job_words import outcome_words, time_words
from lamplighter.core.live_path import live_path
from lamplighter.core.session_privacy import private_now
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import before_of, is_outside
from lamplighter.ports import (
    NOTHING_NEW,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Asker,
    CameBefore,
    Event,
    EventLog,
    Failure,
    JobLedger,
    JobStore,
    OccurrenceRow,
    RowsQuery,
    ScheduledJob,
    Standing,
    from_stored,
    may_know,
    run_asker,
)

# The runs told, not counting the times that found nothing new.
MOST_RUNS = 5
# What you wrote in their chats: the newest messages, and how much of each.
MOST_MESSAGES = 6
MOST_MESSAGE_CHARS = 600
# Rows of the ledger read at a time, walking back.
_PAGE = 50


@dataclass(frozen=True, slots=True)
class JobStores:
    """What a job's past is read from: its setup, its rows and its runs' logs."""

    saved: JobStore
    ledger: JobLedger
    log: EventLog


@dataclass(frozen=True, slots=True)
class _PastRun:
    # One earlier time of the job that ran, its session's live path, and how
    # its last attempt ended, or None while it is open.
    row: OccurrenceRow
    events: Sequence[Event]
    end: Event | None
    said: JobEnding | None


async def came_before(
    row: OccurrenceRow, stores: JobStores
) -> CameBefore | None | Failure:
    """Give what the run of `row` is told of its job's past, or None with none.

    What a private run wrote, and what you wrote in its chat, is left out for
    a job that isn't private. So is a chat you made private since, or deleted.
    """
    job = job_of(row)
    asker = run_asker(job.private)
    standing = await _standing(job, asker, stores)
    if isinstance(standing, Failure):
        return standing
    runs = await _last_runs(row, asker, stores)
    if isinstance(runs, Failure):
        return runs
    asked = await _open_question(runs, asker, stores.log)
    if isinstance(asked, Failure):
        return asked
    zone = ZoneInfo(job.zone)
    told = [
        *([] if standing is None else _standing_lines(standing, zone)),
        *_run_lines(runs, zone),
        *([] if asked is None else _question_lines(asked, zone)),
    ]
    said = [*_your_lines(runs, zone), *_kept_on_lines(job)]
    if not told and not said:
        return None
    read_outside = any(holds_outside_text(e) for run in runs for e in run.events)
    return CameBefore(
        told="\n".join(told),
        said="\n".join(said),
        outside=read_outside
        or (standing is not None and standing.outside)
        or (asked is not None and asked.outside),
        asks_in=None if asked is None else asked.session_id,
    )


def told_before(events: Sequence[Event]) -> CameBefore | None:
    """Give what the first attempt in a job's session was told of the past."""
    told = (before_of(e.payload) for e in events if e.type == USER_MESSAGE)
    return next((before for before in told if before is not None), None)


async def readable_events(
    session_id: str, asker: Asker, log: EventLog
) -> Sequence[Event] | None | Failure:
    """Give a session's events if the asker may know of it, or None.

    A session you deleted has none left, so it is as if it never was.
    """
    events = await log.read(session_id, 0)
    if isinstance(events, Failure) or not events:
        return events if isinstance(events, Failure) else None
    private = await private_now(session_id, events, log)
    if isinstance(private, Failure):
        return private
    return events if may_know(asker, private) else None


async def _standing(
    job: ScheduledJob, asker: Asker, stores: JobStores
) -> Standing | None | Failure:
    every = await stores.saved.all()
    if isinstance(every, Failure):
        return every
    found = next((one.standing for one in every if one.job.id == job.id), None)
    if found is None or not may_know(asker, found.private):
        return None
    events = await readable_events(found.session_id, asker, stores.log)
    if events is None or isinstance(events, Failure):
        return events
    return found


async def _last_runs(
    row: OccurrenceRow, asker: Asker, stores: JobStores
) -> list[_PastRun] | Failure:
    # Newest first. Runs are counted and not times: a job that looks every
    # few minutes has hundreds of times at which it ran nothing.
    found: list[_PastRun] = []
    older_than = (row.due_at, row.key)
    while True:
        page = await stores.ledger.page(
            RowsQuery(job_id=row.job_id, older_than=older_than, limit=_PAGE)
        )
        if isinstance(page, Failure):
            return page
        for older in page:
            run = await _past_run(older, asker, stores.log)
            if isinstance(run, Failure):
                return run
            if run is not None:
                found.append(run)
            if len(found) == MOST_RUNS:
                return found
        if len(page) < _PAGE:
            return found
        older_than = (page[-1].due_at, page[-1].key)


async def _past_run(
    row: OccurrenceRow, asker: Asker, log: EventLog
) -> _PastRun | None | Failure:
    # A job that looks every few minutes has many times with nothing new, and
    # none of their logs need reading.
    if row.session_id is None or row.reason == NOTHING_NEW:
        return None
    events = await readable_events(row.session_id, asker, log)
    if events is None or isinstance(events, Failure):
        return events
    ours = [
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") in JOB_TRIGGERS
    ]
    if not ours:
        return None
    ends = (e for e in events if e.type == RUN_END and e.run_id == ours[-1])
    end = next(ends, None)
    saved = None if end is None else end.payload.get("job_ending")
    said = None if saved is None else from_stored(JobEnding, saved)
    return _PastRun(row, live_path(events), end, said)


@dataclass(frozen=True, slots=True)
class _StillOpen:
    # A question of an earlier run that you have not answered.
    session_id: str
    question: JobQuestion
    at: str
    outside: bool


async def _open_question(
    runs: Sequence[_PastRun], asker: Asker, log: EventLog
) -> _StillOpen | None | Failure:
    # The newest run asked it, or was told that an older one had. That one
    # may be further back than the runs told here, so the newest run's own
    # brief names its session.
    if not runs:
        return None
    newest = runs[0]
    session_id = newest.row.session_id
    events: Sequence[Event] | None | Failure = newest.events
    if question_of(newest.events) is None:
        told = told_before(newest.events)
        session_id = None if told is None else told.asks_in
        if session_id is None:
            return None
        events = await readable_events(session_id, asker, log)
        if events is None or isinstance(events, Failure):
            return events
    found = open_question(events)
    if found is None or session_id is None:
        return None
    outside = any(holds_outside_text(event) for event in events)
    return _StillOpen(session_id, found.question, found.at, outside)


def _standing_lines(standing: Standing, zone: ZoneInfo) -> list[str]:
    at = time_words(standing.due_at, zone)
    headline = standing.headline
    if standing.line:
        stop = "" if headline.endswith((".", "!", "?", "…")) else "."
        headline = f"{headline}{stop} {standing.line}"
    lines = [f"Where the job stands, as its run of {at} wrote it: {headline}"]
    if standing.next:
        steps = [
            step.text if step.date is None else f"{step.text} ({step.date})"
            for step in standing.next
        ]
        lines.append(f"What comes next: {'; '.join(steps)}")
    return lines


def _run_lines(runs: Sequence[_PastRun], zone: ZoneInfo) -> list[str]:
    if not runs:
        return []
    lines = ["The last runs of the job, newest first:"]
    for run in runs:
        line = f"- {time_words(run.row.due_at, zone)}, {_outcome(run)}"
        lines.append(line if run.said is None else f"{line}: {run.said.headline}")
        question = question_of(run.events)
        if question is not None:
            lines.append(f"  It asked: {question.text}")
    return lines


def _outcome(run: _PastRun) -> str:
    # The row may wait for its reply to be delivered, long after the run
    # itself ended.
    row, end = run.row, run.end
    if end is not None and row.state in ("running", "waiting"):
        reason, detail = end.payload.get("reason"), end.payload.get("detail")
        done = reason == "done"
        row = replace(
            row,
            state="ok" if done else "failed",
            reason=None if done else f"{reason}:{detail}",
        )
    return outcome_words(row, None if run.said is None else run.said.ending)


def _question_lines(asked: _StillOpen, zone: ZoneInfo) -> list[str]:
    answers = " / ".join(asked.question.answers)
    return [
        f"Still open since {time_words(asked.at, zone)}, with no answer yet:"
        f" {asked.question.text} ({answers})"
    ]


def _your_lines(runs: Sequence[_PastRun], zone: ZoneInfo) -> list[str]:
    yours = [event for run in runs for event in run.events if _is_yours(event)]
    newest = sorted(yours, key=lambda event: event.pos)[-MOST_MESSAGES:]
    if not newest:
        return []
    lines = ["What the person wrote in the chats of those runs, oldest first:"]
    lines.extend(f"- {time_words(e.at, zone)}, {_your_words(e)}" for e in newest)
    return lines


def _is_yours(event: Event) -> bool:
    # Your own words: no brief, no forwarded text, and no message that was
    # only an image or a file.
    if event.type != USER_MESSAGE or event.payload.get("job_id") is not None:
        return False
    text = event.payload.get("text")
    typed = isinstance(text, str) and bool(text.strip())
    return typed and not is_outside(event.payload)


def _your_words(event: Event) -> str:
    text = str(event.payload["text"]).strip()
    if event.payload.get("answers") is None:
        if len(text) > MOST_MESSAGE_CHARS:
            text = f"{text[:MOST_MESSAGE_CHARS]}…"
        # As JSON, so that a line of yours never reads as a line of this list.
        return f"they wrote: {json.dumps(text, ensure_ascii=False)}"
    if text == SKIPPED:
        return "they skipped the question."
    return f"they chose the answer: {json.dumps(text, ensure_ascii=False)}"


def _kept_on_lines(job: ScheduledJob) -> list[str]:
    words = None if job.until is None else job.until.words
    if words is None or job.kept_on != words:
        return []
    return [
        "A run said that the job is over, and the person chose to keep it going."
        " Go on with it, and don't say again that it is over."
    ]
