"""The attention list's entries for runs that asked, failed or were not checked.

Each session's newest run is read, as the fold holds it: a later run in
the same session means you carried on there. A run you marked seen is
never an entry, and neither is a rehearsal's, which does nothing in the
world, nor a helper's, whose end its parent run takes up. Pure.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import SessionFold
from lamplighter.ports import owner_records as records
from lamplighter.ports import utc_text

CHOICE_LINE = "Lamplighter asked you something."
# How long a failed run stays in the list when you do not mark it seen.
FAILED_SHOWN = timedelta(days=30)


def run_entries(
    folds: Sequence[SessionFold], now: datetime
) -> tuple[records.AttentionEntry, ...]:
    """Give an entry for each session's newest run that needs you, and each open choice.

    A failed run is one that ended `failed`, or whose check failed, in the
    last 30 days. A run not finished is a job's that said it couldn't, with
    what it said was missing, whatever its check found. A run not checked is
    one that ended with a verdict of `unknown`, and that you did not stop
    yourself. The last two, of a job, stop being entries once a later run of
    the same job has started.
    """
    newest_of_job = _newest_starts(folds)
    since = utc_text(now - FAILED_SHOWN)
    entries: list[records.AttentionEntry] = []
    for fold in folds:
        session, run, choice = fold.session, fold.run, fold.choice
        if choice is not None:
            entries.append(_choice_entry(choice))
        if session is None or run is None or run.seen or run.ended_at is None:
            continue
        if choice is not None and choice.run == run.id:
            # It ended with the question, so there was nothing to check yet.
            continue
        job = session.job
        if session.session_kind not in _WHERE or (job is not None and job.rehearsal):
            continue
        if _failed(run) and run.ended_at >= since:
            entries.append(_entry("failed_run", session, run))
        elif _run_again(run, job, newest_of_job):
            continue
        elif _unfinished(run):
            entries.append(_entry("unfinished_run", session, run))
        elif _unchecked(run):
            entries.append(_entry("unchecked_run", session, run))
    return tuple(entries)


def _failed(run: records.Run) -> bool:
    verdict = run.verdict
    return run.reason == "failed" or (verdict is not None and verdict.outcome == "fail")


def _unfinished(run: records.Run) -> bool:
    said = run.job_ending
    return said is not None and said.ending == "could_not_finish"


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
        session, run = fold.session, fold.run
        if session is None or run is None or session.job is None:
            continue
        name = session.job.job
        if session.job.rehearsal or newest.get(name, "") >= run.started_at:
            continue
        newest[name] = run.started_at
    return newest


def _run_again(
    run: records.Run, job: records.JobName | None, newest: dict[str, str]
) -> bool:
    return job is not None and newest.get(job.job, "") > run.started_at


def _entry(
    kind: records.AttentionKind, session: records.Session, run: records.Run
) -> records.AttentionEntry:
    assert run.ended_at is not None
    job = session.job
    return records.AttentionEntry(
        id=f"{kind}:{run.id}",
        kind=kind,
        since=run.ended_at,
        line=marked(_line(kind, session), "harness"),
        said=_said(run),
        session=session.id,
        run=run.id,
        job=None if job is None else job.job,
    )


def _choice_entry(choice: records.ChoiceItem) -> records.AttentionEntry:
    # The question is not said: a private chat's would reach the menu bar.
    return records.AttentionEntry(
        id=f"choice:{choice.id}",
        kind="choice",
        since=choice.at,
        line=marked(CHOICE_LINE, "harness"),
        session=choice.session,
        run=choice.run,
    )


def _said(run: records.Run) -> records.MarkedText | None:
    if _failed(run):
        # A run that ended on its own has no detail: only its check says why
        # it failed.
        found = run.verdict.evidence if run.verdict else ()
        return run.detail or (found[0].text if found else None)
    return run.job_ending.headline if run.job_ending and _unfinished(run) else None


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
    return f"{where} ended, and no check could judge it."
