"""The attention list's entries for runs that failed or that no check could judge."""

import dataclasses
from datetime import UTC, datetime

from lamplighter.core.link import FAILED_SHOWN, run_entries
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import Outside, SessionFold
from lamplighter.ports import owner_records as records
from lamplighter.ports import side_log_id, utc_text
from tests.owner_link.samples import sample_record

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
ENDED = "2026-12-20T08:00:00.000Z"


def verdict(outcome: str) -> records.Verdict:
    return dataclasses.replace(sample_record(records.Verdict), outcome=outcome)


def ending(said: records.JobEndingKind, must: str | None) -> records.JobEnding:
    return records.JobEnding(
        ending=said,
        headline=marked("No Gmail account", "model"),
        user_must=None if must is None else marked(must, "model"),
        otherwise=None
        if must is None
        else marked("The trip goes on without Leo", "model"),
    )


def fold(
    session_id: str,
    *,
    reason: str | None = "done",
    outcome: str | None = None,
    job: records.JobName | None = None,
    name: str | None = None,
    kind: records.SessionKind = "chat",
    started_at: str = "2026-12-20T07:00:00.000Z",
    ended_at: str | None = ENDED,
    seen: bool = False,
    said: records.JobEndingKind | None = None,
    must: str | None = None,
) -> SessionFold:
    session = dataclasses.replace(
        sample_record(records.Session),
        id=session_id,
        job=job,
        name=name,
        session_kind=kind if job is None else "job",
    )
    run = dataclasses.replace(
        sample_record(records.Run),
        id=f"run-of-{session_id[:4]}-{started_at[11:19]}",
        session=session_id,
        trigger="message" if job is None else "job",
        started_at=started_at,
        ended_at=ended_at,
        reason=reason,
        # As the service gives it: a run that ended on its own has none.
        detail=None
        if reason == "done"
        else marked("The model gave no answer.", "harness"),
        verdict=None if outcome is None else verdict(outcome),
        seen=seen,
        job_ending=None if said is None else ending(said, must),
    )
    return SessionFold(
        session_id=session_id,
        side_log=side_log_id(session_id),
        outside=Outside(),
        session=session,
        run=run,
    )


def job(name: str, rehearsal: bool = False) -> records.JobName:
    return records.JobName(job=name, kept_here=False, rehearsal=rehearsal)


def kinds(*folds: SessionFold) -> list[tuple[str, str]]:
    return [(one.kind, one.id) for one in run_entries(folds, NOW)]


def test_a_failed_run_and_a_run_whose_check_failed_each_need_you() -> None:
    failed = fold("a" * 64, reason="failed")
    check_failed = fold("b" * 64, outcome="fail")
    entries = run_entries((failed, check_failed), NOW)

    assert [one.kind for one in entries] == ["failed_run", "failed_run"]
    first = entries[0]
    assert first.run is not None and failed.run is not None
    assert (first.id, first.run, first.session, first.since) == (
        f"failed_run:{failed.run.id}",
        failed.run.id,
        "a" * 64,
        ENDED,
    )
    assert first.line.source == "harness"
    assert first.line.text == "A run in a chat failed."


def test_a_failed_run_says_what_ended_it_or_what_its_check_found() -> None:
    failed = fold("a" * 64, reason="failed", outcome="unknown")
    check_failed = fold("b" * 64, outcome="fail")
    said = [one.said for one in run_entries((failed, check_failed), NOW)]
    evidence = sample_record(records.Verdict).evidence
    assert said == [marked("The model gave no answer.", "harness"), evidence[0].text]

    assert check_failed.run is not None
    silent = dataclasses.replace(verdict("fail"), evidence=())
    run = dataclasses.replace(check_failed.run, verdict=silent)
    [entry] = run_entries((dataclasses.replace(check_failed, run=run),), NOW)
    assert entry.said is None


def test_a_run_no_check_could_judge_needs_you_once_it_ended_by_itself() -> None:
    unchecked = fold("a" * 64, outcome="unknown")
    at_limit = fold("b" * 64, reason="limit", outcome="unknown")
    you_stopped = fold("c" * 64, reason="stopped", outcome="unknown")
    passed = fold("d" * 64, outcome="pass")
    no_verdict = fold("e" * 64)

    found = kinds(unchecked, at_limit, you_stopped, passed, no_verdict)
    assert [kind for kind, _ in found] == ["unchecked_run", "unchecked_run"]
    assert found[0][1].startswith("unchecked_run:run-of-aaaa")


def test_a_run_still_going_or_marked_seen_needs_nothing() -> None:
    going = fold("a" * 64, reason=None, ended_at=None, outcome="fail")
    seen = fold("b" * 64, reason="failed", seen=True)
    assert kinds(going, seen) == []


def test_a_session_with_no_run_or_not_yet_started_needs_nothing() -> None:
    empty = fold("a" * 64)
    no_run = dataclasses.replace(empty, run=None)
    not_started = dataclasses.replace(empty, session=None)
    assert kinds(no_run, not_started) == []


def test_a_failed_run_drops_out_after_thirty_days() -> None:
    last_day = utc_text(NOW - FAILED_SHOWN)
    too_old = utc_text(NOW - FAILED_SHOWN - FAILED_SHOWN / 30 / 24 / 3600)
    kept = fold("a" * 64, reason="failed", ended_at=last_day)
    gone = fold("b" * 64, reason="failed", ended_at=too_old)
    assert [kind for kind, _ in kinds(kept, gone)] == ["failed_run"]
    assert kinds(gone) == []


def test_a_run_not_checked_stays_however_old_it_is() -> None:
    old = fold("a" * 64, outcome="unknown", ended_at="2026-01-01T00:00:00.000Z")
    assert [kind for kind, _ in kinds(old)] == ["unchecked_run"]


def test_a_rehearsal_s_run_never_needs_you() -> None:
    rehearsal = fold("a" * 64, reason="failed", job=job("tidy", rehearsal=True))
    unchecked = fold("b" * 64, outcome="unknown", job=job("tidy", rehearsal=True))
    assert kinds(rehearsal, unchecked) == []


def test_a_job_s_run_not_checked_goes_once_the_job_runs_again() -> None:
    older = fold(
        "a" * 64,
        outcome="unknown",
        job=job("tidy"),
        started_at="2026-12-20T06:00:00.000Z",
    )
    newer = fold(
        "b" * 64,
        reason=None,
        ended_at=None,
        job=job("tidy"),
        started_at="2026-12-20T07:30:00.000Z",
    )
    other_job = fold(
        "c" * 64,
        outcome="unknown",
        job=job("other"),
        started_at="2026-12-20T05:00:00.000Z",
    )
    rehearsed = fold(
        "d" * 64,
        reason=None,
        ended_at=None,
        job=job("other", rehearsal=True),
        started_at="2026-12-20T07:40:00.000Z",
    )

    found = run_entries((older, newer, other_job, rehearsed), NOW)
    assert [(one.kind, one.job) for one in found] == [("unchecked_run", "other")]
    assert older.run is not None
    assert kinds(older) == [("unchecked_run", f"unchecked_run:{older.run.id}")]


def test_a_job_that_said_it_could_not_finish_needs_you_with_what_was_missing() -> None:
    unfinished = fold(
        "a" * 64, outcome="pass", job=job("mail"), said="could_not_finish"
    )
    done = fold("b" * 64, outcome="pass", job=job("tidy"), said="done")
    quiet = fold("c" * 64, outcome="pass", job=job("watch"), said="nothing_new")

    (entry,) = run_entries((unfinished, done, quiet), NOW)
    assert (entry.kind, entry.job) == ("unfinished_run", "mail")
    assert entry.line.text == "A job's run couldn't finish."
    assert entry.said == marked("No Gmail account", "model")


def test_a_run_is_named_for_the_worst_that_is_known_of_it() -> None:
    failed = fold("a" * 64, outcome="fail", job=job("mail"), said="could_not_finish")
    unchecked = fold(
        "b" * 64, outcome="unknown", job=job("tidy"), said="could_not_finish"
    )
    assert [kind for kind, _ in kinds(failed, unchecked)] == [
        "failed_run",
        "unfinished_run",
    ]


def test_a_job_s_unfinished_run_goes_once_the_job_runs_again() -> None:
    older = fold(
        "a" * 64,
        outcome="pass",
        job=job("mail"),
        started_at="2026-12-20T06:00:00.000Z",
        said="could_not_finish",
    )
    again = fold("b" * 64, outcome="pass", job=job("mail"), said="done")
    assert kinds(older, again) == []


def test_a_job_s_failed_run_stays_when_the_job_runs_again() -> None:
    failed = fold(
        "a" * 64,
        reason="failed",
        job=job("tidy"),
        started_at="2026-12-20T06:00:00.000Z",
    )
    again = fold(
        "b" * 64, outcome="pass", job=job("tidy"), started_at="2026-12-20T07:30:00.000Z"
    )
    assert [one.kind for one in run_entries((failed, again), NOW)] == ["failed_run"]


def test_the_line_says_where_the_run_was_and_names_nothing_you_wrote() -> None:
    of_job = fold("a" * 64, reason="failed", job=job("tidy"))
    named = fold("b" * 64, outcome="unknown", name="Taxes")
    coding = fold("c" * 64, reason="failed", kind="coding")
    review = fold("d" * 64, reason="failed", kind="review")
    entries = run_entries((of_job, named, coding, review), NOW)
    assert [one.line.text for one in entries] == [
        "A job's run failed.",
        "A run in a chat ended, and no check could judge it.",
        "A run in a coding session failed.",
        "A run in a review failed.",
    ]
    assert [one.job for one in entries] == ["tidy", None, None, None]


def test_a_helper_s_run_needs_you_only_through_its_parent() -> None:
    helper = fold("a" * 64, reason="failed", kind="helper")
    assert kinds(helper) == []


def test_a_failed_run_s_entry_says_how_it_ended_and_an_unchecked_one_s_nothing() -> (
    None
):
    failed = fold("a" * 64, reason="failed", job=job("mail"), said="done")
    unchecked = fold("b" * 64, outcome="unknown")
    entries = run_entries((failed, unchecked), NOW)
    assert [(one.kind, one.said) for one in entries] == [
        ("failed_run", marked("The model gave no answer.", "harness")),
        ("unchecked_run", None),
    ]


def test_a_job_that_left_you_something_to_do_says_what_and_what_goes_wrong() -> None:
    news = fold("a" * 64, outcome="pass", job=job("tidy"), said="done")
    yours = fold(
        "b" * 64, outcome="pass", job=job("school"), said="done", must="Sign the form"
    )

    (entry,) = run_entries((news, yours), NOW)
    assert (entry.kind, entry.job) == ("yours_to_do", "school")
    assert entry.line.text == "A job's run left you something to do."
    assert entry.said == marked("Sign the form", "model")
    assert entry.otherwise == marked("The trip goes on without Leo", "model")


def test_what_a_job_left_you_stays_when_the_job_runs_again() -> None:
    # The later run found nothing new, and the form still isn't signed.
    left = fold(
        "a" * 64,
        outcome="pass",
        job=job("school"),
        started_at="2026-12-20T06:00:00.000Z",
        said="done",
        must="Sign the form",
    )
    again = fold("b" * 64, outcome="pass", job=job("school"), said="nothing_new")
    assert [kind for kind, _ in kinds(left, again)] == ["yours_to_do"]


def test_what_a_job_left_you_goes_when_you_mark_it_and_after_thirty_days() -> None:
    marked_seen = fold(
        "a" * 64, job=job("school"), said="done", must="Sign the form", seen=True
    )
    old = fold(
        "b" * 64,
        job=job("tax"),
        said="done",
        must="Sign the form",
        ended_at="2026-11-01T00:00:00.000Z",
    )
    assert kinds(marked_seen, old) == []


def test_a_job_that_could_not_finish_without_you_is_one_entry_with_both() -> None:
    stuck = fold(
        "a" * 64, job=job("tax"), said="could_not_finish", must="Set a new password"
    )
    (entry,) = run_entries((stuck,), NOW)
    assert entry.kind == "unfinished_run"
    assert entry.said == marked("No Gmail account", "model")
    assert entry.otherwise == marked("The trip goes on without Leo", "model")


def test_a_failed_run_keeps_its_own_reason_and_no_guess_at_what_goes_wrong() -> None:
    failed = fold(
        "a" * 64, reason="failed", job=job("tax"), said="done", must="Sign the form"
    )
    (entry,) = run_entries((failed,), NOW)
    assert (entry.kind, entry.otherwise) == ("failed_run", None)


def test_what_a_check_told_does_not_hide_a_run_of_yours_that_failed() -> None:
    chat = fold("a" * 64, reason="failed")
    told = fold("a" * 64, started_at="2026-12-20T08:00:00.000Z", must="Sign it").run
    assert chat.run is not None and told is not None
    told = dataclasses.replace(told, trigger="found")
    after = dataclasses.replace(chat, run=told, own_run=chat.run, found_runs=(told,))
    assert kinds(after) == [
        ("failed_run", f"failed_run:{chat.run.id}"),
        ("yours_to_do", f"yours_to_do:{told.id}"),
    ]
