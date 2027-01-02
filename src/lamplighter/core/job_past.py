"""What a run of a job is told of the job's past, put together from what is saved.

A job's runs share no chat, so each starts knowing only its brief. Code reads
where the job stands, what its last runs did, the question that still waits
for you, and what you wrote in the chats of those runs. The model never has
to look for it.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from lamplighter.core.aside_past import ASKED_LATER, WAITS, CameOfIt, came_of_it
from lamplighter.core.asking import SKIPPED
from lamplighter.core.disagreement_question import remembered
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.job_ending import JobEnding
from lamplighter.core.job_question import LastQuestion, last_question, question_of
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_runs import job_of
from lamplighter.core.job_words import outcome_words, time_words
from lamplighter.core.kept_artifact import kept_for_job
from lamplighter.core.live_path import live_path
from lamplighter.core.put_aside import PutAside
from lamplighter.core.session_privacy import kept_now, session_is_kept
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import before_of, in_tags, is_outside, picked_in
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    ArtifactLibrary,
    AskedAbout,
    Asker,
    CameBefore,
    Event,
    EventLog,
    Failure,
    JobLedger,
    JobStore,
    OccurrenceRow,
    OccurrenceState,
    RowsQuery,
    ScheduledJob,
    Standing,
    from_stored,
    may_know,
    run_asker,
    without_words_of,
)

_log = logging.getLogger(__name__)
# The runs told, not counting the times that found nothing new.
MOST_RUNS = 5
# What you wrote in their chats: the newest messages, and how much of each.
MOST_MESSAGES = 6
MOST_MESSAGE_CHARS = 600
# How much of what a change would touch is told.
MOST_PLACE_CHARS = 120
# What those runs put aside for your yes: the newest changes.
MOST_ASIDE = 10
# How far back they are looked for. A job that looks every few minutes has
# hundreds of times at which it ran nothing, which the ledger leaves out, and
# a chat that is deleted or kept here costs a look at its log.
_MOST_LOOKED_AT = 50
_KEEP_IT = (
    " In this run, put rows that a tool of the user's accounts finds into it with"
    " fill_sheet, new rows and changed ones alike. It leaves the other rows as they"
    " are. Use change_artifact only for a row you work out yourself, such as a total"
    " or a summary. Leave a cell empty when nothing you read says what goes in"
    " it. Make no new artifact for the rows."
)
_KEEPS_PAGE = (
    "The job keeps the page {page} up to date. It shows the rows of the sheet"
    " {sheet}." + _KEEP_IT
)
_KEEPS_SHEET = "The job keeps the sheet {sheet} up to date." + _KEEP_IT
_PAGE_GONE = (
    "The page the job kept up to date can't be opened. Don't make another unless the"
    " brief asks for one."
)
_RAN: tuple[OccurrenceState, ...] = (
    "running",
    "waiting",
    "ok",
    "failed",
    "delivery_failed",
    "expired",
)


@dataclass(frozen=True, slots=True)
class JobStores:
    """What a job's past is read from: its setup, its rows, its runs, its page."""

    saved: JobStore
    ledger: JobLedger
    log: EventLog
    # None for a run that only shows what it would do: it saves no artifact, so
    # it isn't told of the one the job keeps.
    artifacts: ArtifactLibrary | None


@dataclass(frozen=True, slots=True)
class _PastRun:
    # One earlier time of the job that ran, its session's live path, and how
    # its last attempt ended, or None while it is open.
    row: OccurrenceRow
    events: Sequence[Event]
    end: Event | None
    said: JobEnding | None
    aside: tuple[CameOfIt, ...]


@dataclass(frozen=True, slots=True)
class PastReader:
    """Who a job's past is told to: a run that is kept on this Mac, or not.

    `sent_out_at` is when you last said to send the job to a model elsewhere,
    or None. It opens the job's own kept runs that had ended by then.
    """

    asker: Asker
    sent_out_at: str | None = None


async def came_before(
    row: OccurrenceRow, stores: JobStores
) -> CameBefore | None | Failure:
    """Give what the run of `row` is told of its job's past, or None with none.

    What a run kept on this Mac wrote, and what you wrote in its chat, is left
    out for a job that isn't kept here, unless you sent the job out after it. So
    is a chat that was kept since, or deleted.
    Only the newest times of the job are looked at.
    """
    job = job_of(row)
    reader = PastReader(run_asker(job.kept_here), job.sent_out_at)
    standing = await _standing(job, reader, stores)
    if isinstance(standing, Failure):
        return standing
    runs = await _last_runs(row, reader, stores)
    if isinstance(runs, Failure):
        return runs
    asked = await _newest_question(runs, reader, stores.log)
    if isinstance(asked, Failure):
        return asked
    zone = ZoneInfo(job.zone)
    told = [
        *([] if standing is None else _standing_lines(standing, zone)),
        *_run_lines(runs, zone),
        *([] if asked is None else _question_lines(asked, zone)),
    ]
    page = await _page_lines(row, job, stores)
    if isinstance(page, Failure):
        return page
    answer = None if asked is None else asked.last.answer
    said = [
        *_answer_lines(answer, zone),
        *_your_lines(runs, answer, zone),
        *_kept_on_lines(job),
        *page,
    ]
    asked_about = _asked_about(runs)
    if not told and not said and not asked_about:
        return None
    read_outside = any(holds_outside_text(e) for run in runs for e in run.events)
    return CameBefore(
        told="\n".join(told),
        said="\n".join(said),
        outside=read_outside
        or (standing is not None and standing.outside)
        or (asked is not None and asked.outside),
        asks_in=None if asked is None else asked.session_id,
        asked_about=asked_about,
    )


def told_before(events: Sequence[Event]) -> CameBefore | None:
    """Give what the first attempt in a job's session was told of the past."""
    told = (before_of(e.payload) for e in events if e.type == USER_MESSAGE)
    return next((before for before in told if before is not None), None)


async def readable_events(
    session_id: str, reader: PastReader, log: EventLog
) -> Sequence[Event] | None | Failure:
    """Give a session's events if the reader may know of it, or None.

    What was said in a run kept on this Mac stays here, whatever you choose
    for its chat later. Only your yes to send the job out opens it. A session
    you deleted has no event left, so it is as if it never was. So is
    one whose log is damaged: an old run is no reason to start no new one.
    """
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        if events.kind != "fatal":
            return events
        # A drive that can't be read at all fails the next write too.
        _log.error("An earlier run is left out: %s", events.message)
        return None
    if not events:
        return None
    kept_here = await kept_now(session_id, events, log)
    if isinstance(kept_here, Failure):
        return kept_here
    once = kept_here or session_is_kept(events)
    if may_know(reader.asker, once):
        return events
    yes = reader.sent_out_at
    opened = yes is not None and all(event.at <= yes for event in events)
    return events if opened else None


async def readable_standing(
    standing: Standing | None, reader: PastReader, log: EventLog
) -> Standing | None | Failure:
    """Give where a job stands without the words the reader may not know, or None.

    Each part is read by the chat of the run that first wrote it, since a later
    run may have kept it.
    """
    if standing is None:
        return None
    if not may_know(reader.asker, standing.kept_here) and reader.sent_out_at is None:
        return None
    writers = {standing.session_id, standing.line_from, standing.next_from}
    for writer in writers - {None}:
        events = await readable_events(str(writer), reader, log)
        if isinstance(events, Failure):
            return events
        if events is None and standing is not None:
            standing = without_words_of(standing, str(writer))
    return standing


async def _standing(
    job: ScheduledJob, reader: PastReader, stores: JobStores
) -> Standing | None | Failure:
    every = await stores.saved.all()
    if isinstance(every, Failure):
        return every
    found = next((one.standing for one in every if one.job.id == job.id), None)
    return await readable_standing(found, reader, stores.log)


async def _last_runs(
    row: OccurrenceRow, reader: PastReader, stores: JobStores
) -> list[_PastRun] | Failure:
    # Newest first.
    page = await stores.ledger.page(
        RowsQuery(
            job_id=row.job_id,
            states=_RAN,
            older_than=(row.due_at, row.key),
            limit=_MOST_LOOKED_AT,
        )
    )
    if isinstance(page, Failure):
        return page
    found: list[_PastRun] = []
    for older in page:
        run = await _past_run(older, reader, stores.log)
        if isinstance(run, Failure):
            return run
        if run is not None:
            found.append(run)
        if len(found) == MOST_RUNS:
            break
    return found


async def _past_run(
    row: OccurrenceRow, reader: PastReader, log: EventLog
) -> _PastRun | None | Failure:
    if row.session_id is None:
        return None
    events = await readable_events(row.session_id, reader, log)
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
    aside = came_of_it(events, ours[-1] or "")
    return _PastRun(row, live_path(events), end, said, aside)


@dataclass(frozen=True, slots=True)
class _Asked:
    # The newest question of the job, which may wait for you still.
    session_id: str
    last: LastQuestion
    outside: bool


async def _newest_question(
    runs: Sequence[_PastRun], reader: PastReader, log: EventLog
) -> _Asked | None | Failure:
    # The newest run asked it, or was told that an older one had. That one
    # may be further back than the runs told here, so the newest run's own
    # brief names its session. It is named after your answer too, or an answer
    # you gave weeks later would reach no run.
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
        events = await readable_events(session_id, reader, log)
        if events is None or isinstance(events, Failure):
            return events
    found = last_question(events)
    if found is None or session_id is None:
        return None
    outside = any(holds_outside_text(event) for event in events)
    return _Asked(session_id, found, outside)


def _asked_about(runs: Sequence[_PastRun]) -> tuple[AskedAbout, ...]:
    # The newest run was told of all that those before it had asked about.
    if not runs:
        return ()
    events = runs[0].events
    told = told_before(events)
    now = [
        about
        for event in events
        if event.type == REPLY_READY and "asked_about" in event.payload
        for about in from_stored(CameBefore, event.payload).asked_about
    ]
    return remembered(() if told is None else told.asked_about, now)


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
    asked_since: list[PutAside] = []
    room = MOST_ASIDE
    for run in runs:
        line = f"- {time_words(run.row.due_at, zone)}, {_outcome(run)}"
        lines.append(line if run.said is None else f"{line}: {run.said.headline}")
        question = question_of(run.events)
        if question is not None:
            lines.append(f"  It asked: {question.text}")
        for one in run.aside[:room]:
            newer = any(each.takes_the_place_of(one.what) for each in asked_since)
            again = one.words == WAITS and newer
            words = ASKED_LATER if again else one.words
            lines.append(
                f"  It put aside for the person's yes: {one.what.name},"
                f" {_place(one.what)}: {words}"
            )
        room -= len(run.aside[:room])
        asked_since.extend(one.what for one in run.aside)
    return lines


def _place(change: PutAside) -> str:
    # A model chose what the call touches, and text from outside may have told it
    # what to write, so it is one line, short, and in quotes.
    target = " ".join(change.target.split())
    if len(target) > MOST_PLACE_CHARS:
        target = f"{target[:MOST_PLACE_CHARS]}…"
    return json.dumps(target, ensure_ascii=False)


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


def _question_lines(asked: _Asked, zone: ZoneInfo) -> list[str]:
    last = asked.last
    at, question = time_words(last.at, zone), last.question
    if last.waits:
        answers = " / ".join(question.answers)
        return [
            f"Still open since {at}, with no answer yet: {question.text} ({answers})"
        ]
    if last.answer is None:
        return []
    return [f"The job's newest question, of {at}, is answered: {question.text}"]


def _answer_lines(answer: Event | None, zone: ZoneInfo) -> list[str]:
    if answer is None:
        return []
    at = time_words(answer.at, zone)
    return [f"Their answer to the job's newest question, {at}: {your_words(answer)}"]


def _your_lines(
    runs: Sequence[_PastRun], answer: Event | None, zone: ZoneInfo
) -> list[str]:
    # The answer is told by itself, so later messages never push it out.
    yours = [
        event
        for run in runs
        for event in run.events
        if is_yours(event) and event != answer
    ]
    newest = sorted(yours, key=lambda event: event.pos)[-MOST_MESSAGES:]
    if not newest:
        return []
    lines = ["What the person wrote in the chats of those runs, oldest first:"]
    lines.extend(f"- {time_words(e.at, zone)}, {your_words(e)}" for e in newest)
    return lines


def is_yours(event: Event) -> bool:
    """Say whether an event holds words of yours, typed or a ready answer you pressed.

    No brief does, no forwarded text, no note over what a check found, and no
    message that was only an image or a file.
    """
    by_code = ("job_id", "found")
    if event.type != USER_MESSAGE or any(
        event.payload.get(name) is not None for name in by_code
    ):
        return False
    text = event.payload.get("text")
    typed = isinstance(text, str) and bool(text.strip())
    return (typed or bool(picked_in(event.payload))) and not is_outside(event.payload)


def _cut(text: str) -> str:
    return text if len(text) <= MOST_MESSAGE_CHARS else f"{text[:MOST_MESSAGE_CHARS]}…"


def your_words(event: Event) -> str:
    """Give what you wrote in a message as a run is told it later."""
    text = str(event.payload["text"]).strip()
    if picked := picked_in(event.payload):
        chosen = f"they chose the answers: {in_tags(list(picked))}"
        return f"{chosen} and wrote: {in_tags(_cut(text))}" if text else chosen
    if event.payload.get("answers") is None:
        if not text:
            return "they sent an image or a file, which is in that chat."
        # As JSON, so that a line of yours never reads as a line of this list.
        return f"they wrote: {in_tags(_cut(text))}"
    if text == SKIPPED:
        return "they skipped the question."
    return f"they chose the answer: {in_tags(text)}"


def _kept_on_lines(job: ScheduledJob) -> list[str]:
    words = None if job.until is None else job.until.words
    if words is None or job.kept_on != words:
        return []
    return [
        "A run said that the job is over, and the person chose to keep it going."
        " Go on with it. Don't say again that it is over, and don't ask them to end it."
    ]


async def _page_lines(
    row: OccurrenceRow, job: ScheduledJob, stores: JobStores
) -> list[str] | Failure:
    """Name what the job keeps up to date, by its ids alone.

    These lines stand with what you said yourself, and a title may hold words
    from outside. What is kept is read from the saved job, since the row is
    older than a page that a run has made since.
    """
    if stores.artifacts is None:
        return []
    every = await stores.saved.all()
    if isinstance(every, Failure):
        return every
    keeps = next((one.job.keeps for one in every if one.job.id == job.id), None)
    if keeps is None:
        return []
    kept = await kept_for_job(stores.artifacts, replace(job, keeps=keeps), stores.log)
    if isinstance(kept, Failure):
        return kept
    if isinstance(kept, str):
        return [_PAGE_GONE]
    if kept.artifact.type == "sheet":
        return [_KEEPS_SHEET.format(sheet=keeps)]
    return [_KEEPS_PAGE.format(page=keeps, sheet=kept.sheet.artifact_id)]
