"""The attention list's entries for runs that asked, failed or were not checked.

Each session's newest run is read, as the fold holds it: a later run in
the same session means you carried on there. A run you marked seen is
never an entry, and neither is a rehearsal's, which does nothing in the
world, nor a helper's, whose end its parent run takes up. Pure.
"""

from collections.abc import Callable, Sequence, Set
from datetime import datetime, timedelta
from typing import TypeGuard

from lamplighter.core.found_run import FOUND
from lamplighter.core.job_ending import words_that_end
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_state import job_state
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import SessionFold
from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.ports import ScheduledJob, utc_text
from lamplighter.ports import owner_records as records

CHOICE_LINE = "Lamplighter asked you something."
JOB_CHOICE_LINE = "A job asked you something."
FOUND_LINE = "A check found something for you to do."
OVER_LINE = "A job says it is finished."
# How long a run that failed, or left you something to do, stays in the list when
# you do not mark it seen.
FAILED_SHOWN = timedelta(days=30)
# Before every saved time, for a run that is an entry at some time or other.
_ANY_TIME = ""


def run_entries(
    folds: Sequence[SessionFold], now: datetime, jobs: Sequence[ScheduledJob] = ()
) -> tuple[records.AttentionEntry, ...]:
    """Give an entry for each session's newest run that needs you, and each open choice.

    A failed run is one that ended `failed`, or whose check failed, in the
    last 30 days. A run not finished is a job's that said it couldn't, with
    what it said was missing, whatever its check found. A run that left you
    something to do is a job's that named what only you can do, and what goes
    wrong without it. A run not checked is one that ended with a verdict of
    `unknown`, and that you did not stop yourself. A job's run not finished or
    not checked stops being an entry once a later run of the same job has
    started. One that failed, or left you something to do, does not: the later
    run did not do it for you. Those two go after 30 days. A run that asked you
    something is listed by its question alone, while that is open. A job's run is
    still told once a follow-up asks about what it put aside.

    `jobs` are the jobs you have. A question of a job's run is listed until you
    end or remove its job, and only when it is the newest the job asked. One
    whose last day has passed may have asked on that day. A job whose newest run
    said that the job is over is listed until you end it or keep it going.
    """
    newest_of_job = _newest_starts(folds)
    since = utc_text(now - FAILED_SHOWN)
    asked = _asked_entries(folds, jobs)
    asking = {entry.run for entry in asked}
    entries = asked + _over_entries(folds, jobs, now)
    for fold in folds:
        session, run = fold.session, _run_told(fold)
        if session is None or not _can_be_told(run, session):
            continue
        kind = _kind(run, since, _run_again(run, session.job, newest_of_job))
        if kind == "failed_run" or (kind is not None and run.id not in asking):
            entries.append(_entry(kind, session, run))
    entries.extend(_found_entries(folds, since, asking))
    return tuple(entries)


def _found_entries(
    folds: Sequence[SessionFold], since: str, asking: Set[str | None]
) -> list[records.AttentionEntry]:
    # Each thing a check left you to do, however many came since you last wrote.
    return [
        _entry("yours_to_do", fold.session, run)
        for fold in folds
        for run in fold.found_runs
        if fold.session is not None
        and run.id not in asking
        and (run.ended_at or "") >= since
    ]


def may_need_you(fold: SessionFold) -> bool:
    """Say whether a session's run or its question can be an entry at any time."""
    session, run = fold.session, _run_told(fold)
    if session is None:
        return False
    if fold.choice is not None or fold.found_runs:
        return True
    return _can_be_told(run, session) and _kind(run, _ANY_TIME, False) is not None


def runs_that_tell_the_rest(folds: Sequence[SessionFold]) -> Sequence[SessionFold]:
    """Give the sessions of one job that `run_entries` holds its others against.

    They are the one with its newest run, the one it asked you something in last,
    and the one whose ended run is the newest.
    """
    newest_of: tuple[Callable[[SessionFold], str | None], ...] = (
        _told_start,
        lambda fold: fold.job_asked_at,
        lambda fold: None if fold.job_run is None else fold.job_run.started_at,
    )
    # The first of those from one moment, as `run_entries` takes it.
    return [
        max(having, key=lambda fold: of(fold) or "")
        for of in newest_of
        if (having := [fold for fold in folds if of(fold)])
    ]


def _run_told(fold: SessionFold) -> records.Run | None:
    # What a job's run put aside is asked about by a run that follows it. That
    # one says nothing of how the job went, so the job's run still tells it,
    # unless the later one failed. What a check found is told apart, below.
    run = fold.run
    if run is not None and run.trigger == FOUND:
        return fold.own_run
    if run is None or run.trigger != FOLLOW_UP or _failed(run):
        return run
    return fold.job_run or run


def _can_be_told(
    run: records.Run | None, session: records.Session
) -> TypeGuard[records.Run]:
    if run is None or run.seen or run.ended_at is None:
        return False
    rehearsed = session.job is not None and session.job.rehearsal
    return session.session_kind in _WHERE and not rehearsed


def _asked_entries(
    folds: Sequence[SessionFold], jobs: Sequence[ScheduledJob]
) -> list[records.AttentionEntry]:
    entries: list[records.AttentionEntry] = []
    # A question asked since took the place of an older one, answered or not.
    asked_at = _newest_asked(folds)
    yours = {job.id for job in jobs if job.ended_at is None}
    for fold in folds:
        choice, job = fold.choice, _asking_job(fold)
        if choice is None:
            continue
        if job is None or (job in yours and choice.at == asked_at.get(job)):
            entries.append(_choice_entry(choice, job))
    return entries


def _newest_asked(folds: Sequence[SessionFold]) -> dict[str, str]:
    newest: dict[str, str] = {}
    for fold in folds:
        if fold.session is None or fold.session.job is None or not fold.job_asked_at:
            continue
        job = fold.session.job.job
        newest[job] = max(newest.get(job, ""), fold.job_asked_at)
    return newest


def _asking_job(fold: SessionFold) -> str | None:
    # A chat of yours under a job's result may ask you something too, and that
    # is no question of the job.
    session, choice = fold.session, fold.choice
    if session is None or session.job is None or choice is None:
        return None
    asked_by = {
        run.trigger for run in (fold.run, fold.job_run) if run and run.id == choice.run
    }
    return session.job.job if asked_by & set(JOB_TRIGGERS) else None


def _over_entries(
    folds: Sequence[SessionFold], jobs: Sequence[ScheduledJob], now: datetime
) -> list[records.AttentionEntry]:
    newest: dict[str, records.Run] = {}
    for fold in folds:
        run = fold.job_run
        if run is None or fold.session is None or fold.session.job is None:
            continue
        name = fold.session.job.job
        if name not in newest or newest[name].started_at < run.started_at:
            newest[name] = run
    return [
        _over_entry(job, newest[job.id])
        for job in jobs
        if job.id in newest and _is_over(job, newest[job.id], now)
    ]


def _is_over(job: ScheduledJob, run: records.Run, now: datetime) -> bool:
    # Words you changed since say another thing than the run looked for.
    said = None if run.job_ending is None else run.job_ending.over
    return said is not None and said == words_that_end(job) and _on(job, now)


def _on(job: ScheduledJob, now: datetime) -> bool:
    return job_state(job, now) == "on"


def _kind(
    run: records.Run, since: str, run_again: bool
) -> records.AttentionKind | None:
    if _failed(run) and (run.ended_at or "") >= since:
        return "failed_run"
    # A run that couldn't finish and names what you must do is one entry, the
    # unfinished one, which carries both.
    if _left_to_you(run) and not _unfinished(run):
        return "yours_to_do" if (run.ended_at or "") >= since else None
    if run_again:
        return None
    if _unfinished(run):
        return "unfinished_run"
    return "unchecked_run" if _unchecked(run) else None


def _failed(run: records.Run) -> bool:
    verdict = run.verdict
    return run.reason == "failed" or (verdict is not None and verdict.outcome == "fail")


def _unfinished(run: records.Run) -> bool:
    said = run.job_ending
    return said is not None and said.ending == "could_not_finish"


def _left_to_you(run: records.Run) -> bool:
    return run.job_ending is not None and run.job_ending.user_must is not None


def _unchecked(run: records.Run) -> bool:
    verdict = run.verdict
    return (
        verdict is not None
        and verdict.outcome == "unknown"
        and run.reason in ("done", "limit")
    )


def _newest_starts(folds: Sequence[SessionFold]) -> dict[str, str]:
    # The start of each job's newest run, in any of its sessions.
    newest: dict[str, str] = {}
    for fold in folds:
        session, start = fold.session, _told_start(fold)
        if session is None or session.job is None or start is None:
            continue
        name = session.job.job
        newest[name] = max(newest.get(name, ""), start)
    return newest


def _told_start(fold: SessionFold) -> str | None:
    # A rehearsal is no run of the job that another could come after.
    run, session = _run_told(fold), fold.session
    rehearsed = session and session.job and session.job.rehearsal
    return None if run is None or rehearsed else run.started_at


def _run_again(
    run: records.Run, job: records.JobName | None, newest: dict[str, str]
) -> bool:
    return job is not None and newest.get(job.job, "") > run.started_at


def _entry(
    kind: records.AttentionKind, session: records.Session, run: records.Run
) -> records.AttentionEntry:
    assert run.ended_at is not None
    job, said = session.job, run.job_ending
    return records.AttentionEntry(
        id=f"{kind}:{run.id}",
        kind=kind,
        since=run.ended_at,
        line=marked(
            FOUND_LINE if run.trigger == FOUND else _line(kind, session), "harness"
        ),
        said=_said(run),
        otherwise=None if _failed(run) or said is None else said.otherwise,
        session=session.id,
        run=run.id,
        job=None if job is None else job.job,
    )


def _over_entry(job: ScheduledJob, run: records.Run) -> records.AttentionEntry:
    assert run.ended_at is not None
    return records.AttentionEntry(
        id=f"job_over:{run.id}",
        kind="job_over",
        since=run.ended_at,
        line=marked(OVER_LINE, "harness"),
        session=run.session,
        run=run.id,
        job=job.id,
    )


def _choice_entry(
    choice: records.ChoiceItem, job: str | None
) -> records.AttentionEntry:
    # The question is not said: a chat's words would reach the menu bar.
    line = CHOICE_LINE if job is None else JOB_CHOICE_LINE
    if choice.app is not None:
        line = f"A chat needs {choice.app.title}."
    return records.AttentionEntry(
        id=f"choice:{choice.id}",
        kind="choice" if choice.app is None else "connect",
        since=choice.at,
        line=marked(line, "harness"),
        session=choice.session,
        run=choice.run,
        job=job,
        app=choice.app,
    )


def _said(run: records.Run) -> records.MarkedText | None:
    if _failed(run):
        # A run that ended on its own has no detail: only its check says why
        # it failed.
        found = run.verdict.evidence if run.verdict else ()
        return run.detail or (found[0].text if found else None)
    if run.job_ending is None:
        return None
    return run.job_ending.headline if _unfinished(run) else run.job_ending.user_must


# Where a run was, in the harness's own words. No name goes in the line:
# a chat's name is yours and a job's comes from its file, and the line is
# marked as the harness's. The entry's ids name the session and the job.
_WHERE: dict[records.SessionKind, str] = {
    "chat": "A run in a chat",
    "coding": "A run in a coding session",
    "review": "A run in a review",
    "job": "A job's run",
}


def _line(kind: records.AttentionKind, session: records.Session) -> str:
    where = _WHERE[session.session_kind]
    if kind == "failed_run":
        return f"{where} failed."
    if kind == "unfinished_run":
        return f"{where} couldn't finish."
    if kind == "yours_to_do":
        return f"{where} left you something to do."
    return f"{where} ended, and no check could judge it."
