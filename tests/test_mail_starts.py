"""Which runs new email starts, and when each job's mark moves."""

import dataclasses
from collections.abc import Mapping

from lamplighter.core import MailLook, MailPlace, mail_plan
from lamplighter.core.mail_starts import MailPlan
from lamplighter.ports import (
    ArrivedMail,
    Every,
    MailMark,
    NewMail,
    SavedMailMark,
    ScheduledJob,
    job_session_id,
    utc_text,
)
from tests.mail_start_kit import mail_job
from tests.schedule_kit import paused, utc

NOW = utc("2026-11-30 07:30:05")
OLD = MailMark("2026-11-30T07:00:00.000Z", "100")
UPTO = MailMark("2026-11-30T07:30:00.000Z", "107")
HERE: MailPlace = ("post-room", "gmail")


def look(
    *ids: str, more: int = 0, before: MailMark = OLD, senders: tuple[str, ...] = ()
) -> MailLook:
    return MailLook(before, senders, NewMail(ids, more, UPTO))


def plan(
    *jobs: ScheduledJob,
    marks: Mapping[MailPlace, MailMark] | None = None,
    looks: Mapping[MailPlace, MailLook] | None = None,
    busy: frozenset[str] = frozenset(),
    newest: Mapping[str, str] | None = None,
) -> MailPlan:
    saved = {HERE: OLD} if marks is None else marks
    return mail_plan(jobs, saved, looks or {}, NOW, busy, newest or {}, {}, {})


def test_a_start_seen_for_the_first_time_counts_mail_from_now_on() -> None:
    found = plan(mail_job(), marks={})
    assert found.rows == ()
    assert found.marks == (SavedMailMark(*HERE, MailMark(utc_text(NOW))),)


def test_new_mail_starts_one_run_that_holds_its_ids_and_moves_the_mark() -> None:
    (row,) = plan(mail_job(), looks={HERE: look("m1", "m2", more=3)}).rows
    assert row.key == "post-room@2026-11-30T07:30:05Z#mail"
    assert row.session_id == job_session_id(row.key)
    assert (row.state, row.mode) == ("running", "on_time")
    assert row.mail == (ArrivedMail("gmail", ("m1", "m2"), 3),)
    assert plan(mail_job(), looks={HERE: look("m1")}).marks == (
        SavedMailMark(*HERE, UPTO),
    )


def test_a_look_that_found_nothing_moves_the_mark_and_starts_nothing() -> None:
    found = plan(mail_job(), looks={HERE: look()})
    assert found == MailPlan((), (SavedMailMark(*HERE, UPTO),))


def test_mail_in_two_accounts_goes_to_one_run() -> None:
    there: MailPlace = ("post-room", "gmail2")
    found = plan(
        mail_job(accounts=("gmail", "gmail2")),
        marks={HERE: OLD, there: OLD},
        looks={HERE: look("m1"), there: look("n1")},
    )
    (row,) = found.rows
    assert row.mail == (ArrivedMail("gmail", ("m1",)), ArrivedMail("gmail2", ("n1",)))
    assert len(found.marks) == 2


def test_each_job_has_a_mark_of_its_own_in_one_account() -> None:
    other: MailPlace = ("filing", "gmail")
    found = plan(
        mail_job(),
        mail_job("filing"),
        marks={HERE: OLD, other: UPTO},
        looks={HERE: look("m1"), other: look("m1")},
    )
    # The other job's look was from an earlier mark than it has now.
    assert [row.job_id for row in found.rows] == ["post-room"]
    assert found.marks == (SavedMailMark(*HERE, UPTO),)


def test_a_look_used_already_or_for_other_senders_starts_nothing() -> None:
    assert plan(mail_job(), marks={HERE: UPTO}, looks={HERE: look("m1")}) == (
        MailPlan((), ())
    )
    jo = mail_job(senders=("jo@larkspur.example",))
    assert plan(jo, looks={HERE: look("m1")}) == MailPlan((), ())


def test_mail_waits_while_a_run_is_open_or_the_job_is_paused() -> None:
    looks = {HERE: look("m1")}
    waits = MailPlan((), ())
    assert plan(mail_job(), looks=looks, busy=frozenset({"post-room"})) == waits
    assert plan(paused(mail_job()), looks=looks) == waits


def test_a_mark_goes_with_its_start_or_its_job() -> None:
    gone = MailPlan((), (SavedMailMark(*HERE, None),))
    looks = {HERE: look("m1")}
    assert plan(looks=looks) == gone
    timed = dataclasses.replace(mail_job(), starts=(Every(60),))
    assert plan(timed, looks=looks) == gone
    ended = dataclasses.replace(mail_job(), ended_at="2026-11-29T00:00:00.000Z")
    assert plan(ended, looks=looks) == gone


def test_a_run_takes_the_first_second_no_other_run_of_the_job_has() -> None:
    looks = {HERE: look("m1")}
    newest = {"post-room": "2026-11-30T07:30:05.000Z"}
    (row,) = plan(mail_job(), looks=looks, newest=newest).rows
    assert row.due_at == "2026-11-30T07:30:06.000Z"
    newest = {"post-room": "2026-11-30T07:00:00.000Z"}
    (row,) = plan(mail_job(), looks=looks, newest=newest).rows
    assert row.due_at == "2026-11-30T07:30:05.000Z"
