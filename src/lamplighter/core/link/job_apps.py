"""The attention list's entries for apps that your jobs asked for and can't use yet.

A job asks in one run after another, and has one entry for each app. Whether
it still needs the app is read from its setup, so connecting the app, telling
the job to go on without it, and changing the job on its page all end the entry.
Pure.
"""

from collections.abc import Mapping, Sequence

from lamplighter.core.accounts import is_account_of, server_of
from lamplighter.core.connect_app import APP_TITLES
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import AppWanted, SessionFold
from lamplighter.ports import ScheduledJob
from lamplighter.ports import owner_records as records


def job_app_entries(
    folds: Sequence[SessionFold], jobs: Mapping[str, ScheduledJob]
) -> tuple[records.AttentionEntry, ...]:
    """Give an entry for each app that the newest run of a job of `jobs` asked for.

    `jobs` are those that are on, by their ids. Whether an account of the app is
    connected already is for the caller to add.
    """
    sessions = _sessions_of_jobs(folds, jobs)
    return tuple(
        _entry(jobs[job_id], wanted, sessions[job_id])
        for job_id in sessions
        for wanted in _asked_lately(sessions[job_id])
        if still_needs(jobs[job_id], wanted.service)
    )


def still_needs(job: ScheduledJob, service: str) -> bool:
    """Say whether a job has no account of the app and wasn't told to do without."""
    has = any(is_account_of(server_of(tool), service) for tool in job.connector_tools)
    return not has and service not in job.without


def _sessions_of_jobs(
    folds: Sequence[SessionFold], jobs: Mapping[str, ScheduledJob]
) -> dict[str, list[SessionFold]]:
    # Each job's sessions, the newest first.
    found: dict[str, list[SessionFold]] = {}
    for fold in folds:
        job = None if fold.session is None else fold.session.job
        if job is not None and not job.rehearsal and job.job in jobs:
            found.setdefault(job.job, []).append(fold)
    for sessions in found.values():
        sessions.sort(key=_began, reverse=True)
    return found


def _began(fold: SessionFold) -> str:
    assert fold.session is not None, "only a session's fold is sorted"
    return fold.session.started_at


def _asked_lately(sessions: Sequence[SessionFold]) -> tuple[AppWanted, ...]:
    # What the newest run that ended asked for, and what a run since has. A run
    # that is still at work may ask later, so the entry stays while it runs.
    newest: dict[str, AppWanted] = {}
    for fold in sessions:
        for wanted in reversed(fold.wanted):
            newest.setdefault(wanted.service, wanted)
        if fold.run is not None and fold.run.ended_at is not None:
            break
    return tuple(newest.values())


def _entry(
    job: ScheduledJob, wanted: AppWanted, sessions: Sequence[SessionFold]
) -> records.AttentionEntry:
    title = APP_TITLES[wanted.service]
    # The time of the first ask, so that putting it off holds although each
    # later run asks again.
    first = min(
        each.at
        for fold in sessions
        for each in fold.wanted
        if each.service == wanted.service
    )
    return records.AttentionEntry(
        id=f"connect:{job.id}:{wanted.service}",
        kind="connect",
        since=first,
        line=marked(f"A job needs {title}.", "harness"),
        said=wanted.why,
        job=job.id,
        run=wanted.run,
        app=records.AppNeeded(service=wanted.service, title=title),
    )
