"""The form you fill in, read as the jobs file reads a job you write by hand."""

import dataclasses

import pytest

from lamplighter.core import form_job, keeps_its_check, new_job_id
from lamplighter.ports import (
    CodingJobLimits,
    Failure,
    JobLimits,
    ScheduledJob,
    read_jobs_file,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_records import JobForm

LIMITS = JobLimits(
    max_steps=30,
    max_seconds=600,
    max_micro_dollars=1_000_000,
    coding=CodingJobLimits(
        repos=("shop",), max_steps=80, max_seconds=1_800, max_micro_dollars=3_000_000
    ),
)
FORM = JobForm(
    name="Notes",
    brief="Read my made-up notes.",
    times=("07:30",),
    reply_place="phone",
    private=False,
    mode="auto",
)


def job_of(table: str) -> ScheduledJob:
    text = f'v = 1\nzone = "UTC"\n[[jobs]]\n{table}\n'
    found = read_jobs_file(text.encode(), LIMITS)
    assert not isinstance(found, Failure), found
    return found.jobs[0]


def formed(form: JobForm, before: ScheduledJob | None = None) -> ScheduledJob:
    job_id = "notes" if before is None else before.id
    found = form_job(form, (job_id, before), "UTC", LIMITS)
    assert isinstance(found, ScheduledJob), found
    return found


@pytest.mark.parametrize(
    ("name", "taken", "found"),
    [
        ("Notes", set[str](), "notes"),
        ("  Morning   news!  ", set[str](), "morning-news"),
        ("Café menu", set[str](), "caf-menu"),
        ("2 a day", set[str](), "job-2-a-day"),
        ("Notes", {"notes"}, "notes-2"),
        ("Notes", {"notes", "notes-2"}, "notes-3"),
        ("a" * 50, set[str](), "a" * 40),
        ("a" * 50, {"a" * 40}, "a" * 38 + "-2"),
        ("ab-" + "c" * 40, {"ab-" + "c" * 37}, "ab-" + "c" * 35 + "-2"),
        ("!!", set[str](), None),
        ("", set[str](), None),
    ],
)
def test_a_new_id_comes_from_the_name_and_is_never_one_taken(
    name: str, taken: set[str], found: str | None
) -> None:
    assert new_job_id(name, taken) == found


def test_a_new_job_s_form_reads_as_the_same_job_written_by_hand() -> None:
    assert formed(FORM) == job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my made-up notes."'
    )


def test_every_field_of_the_form_reaches_its_key() -> None:
    form = JobForm(
        name="Notes",
        brief="B",
        times=("19:00", "07:30"),
        days=("mon", "fri"),
        reply_place="mac",
        private=False,
        catch_up_hours=0,
        wait_hours=3,
        limits=records.JobLimits(steps=5, seconds=60, cost=333_333),
        mode="read_only",
        telling="news_or_problem",
        skill="weekly-report",
        connector_tools=("mail__read",),
        first_look_addresses=("https://example.com/a",),
    )
    assert formed(form) == job_of(
        'id = "notes"\ntimes = ["19:00", "07:30"]\ndays = ["mon", "fri"]\n'
        'brief = "B"\nchannel = "mac"\ncatch_up_hours = 0\n'
        "wait_hours = 3\nmax_steps = 5\nmax_seconds = 60\nmax_dollars = 0.333333\n"
        'permission_mode = "read_only"\ntelling = "news_or_problem"\n'
        'skill = "weekly-report"\n'
        'connector_tools = ["mail__read"]\n'
        'wake_on_change = ["https://example.com/a"]'
    )


def test_a_change_keeps_the_chat_the_job_was_set_up_in() -> None:
    before = job_of('id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nfrom_chat = "c-1"')
    assert formed(FORM, before).from_chat == "c-1"
    assert formed(FORM).from_chat is None


def test_a_change_keeps_takes_away_or_replaces_the_skill() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nskill = "weekly-report"'
    )
    kept = formed(dataclasses.replace(FORM, skill=None), before)
    none = formed(dataclasses.replace(FORM, skill=""), before)
    other = formed(dataclasses.replace(FORM, skill="short-news"), before)
    assert (kept.skill, none.skill, other.skill) == (
        "weekly-report",
        None,
        "short-news",
    )


def test_a_coding_job_names_its_repository_and_base() -> None:
    form = dataclasses.replace(FORM, repo="shop", base="dev")
    job = formed(form)
    assert (job.code, job.base) == ("shop", "dev")


def test_a_change_keeps_what_the_form_does_not_hold() -> None:
    before = job_of(
        'id = "notes"\nevery_minutes = 30\nbrief = "Old"\nenabled = false\n'
        'paused_at = "2026-12-17T09:00:00.000Z"\noutside = true\n'
        'check = "notes-ok"\ncatch_up_hours = 2\nwait_hours = 5'
    )
    form = JobForm(brief="New", reply_place="phone", private=False, mode="auto")
    job = formed(form, before)
    assert job == dataclasses.replace(before, brief="New", check="claims")


def test_a_change_that_leaves_the_words_alone_keeps_the_check() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my made-up notes."\n'
        'check = "notes-ok"'
    )
    form = dataclasses.replace(FORM, times=("09:00",), connector_tools=("mail__read",))
    job = formed(form, before)
    assert job.check == "notes-ok"
    assert keeps_its_check(form, before, job)
    assert (job.times, job.connector_tools) == (("09:00",), ("mail__read",))


def test_a_change_can_ask_for_a_new_check_with_the_words_as_they_are() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my made-up notes."\n'
        'check = "notes-ok"'
    )
    form = dataclasses.replace(FORM, new_check=True)
    job = formed(form, before)
    assert job.brief == before.brief
    assert (job.check, keeps_its_check(form, before, job)) == ("claims", False)


def test_a_job_that_starts_or_stops_coding_keeps_no_check() -> None:
    plain = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my made-up notes."\n'
        'check = "notes-ok"'
    )
    form = dataclasses.replace(FORM, repo="shop")
    coding = formed(form, plain)
    assert (coding.check, keeps_its_check(form, plain, coding)) == ("claims", False)
    assert not keeps_its_check(FORM, coding, plain)


def test_a_change_with_a_new_schedule_takes_the_old_one_away() -> None:
    before = job_of('id = "notes"\ntimes = ["07:30"]\ndays = ["mon"]\nbrief = "B"')
    form = dataclasses.replace(FORM, times=None, every_minutes=15)
    job = formed(form, before)
    assert (job.times, job.days, job.every_minutes) == (None, None, 15)


def test_a_change_can_take_tools_and_a_first_look_away() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nwake_test = "look"\n'
        'connector_tools = ["mail__read"]\ntelling = "news_or_problem"'
    )
    form = dataclasses.replace(
        FORM, connector_tools=(), first_look_addresses=(), telling="always"
    )
    job = formed(form, before)
    assert (job.connector_tools, job.wake_test, job.wake_on_change) == ((), None, None)
    assert job == dataclasses.replace(
        before,
        brief=FORM.brief,
        connector_tools=(),
        wake_test=None,
        telling="always",
        check="claims",
    )


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"times": ("25:00",)}, "times must be"),
        ({"times": None}, "exactly one of"),
        ({"reply_place": "phone", "private": True}, "private = true needs"),
        ({"limits": records.JobLimits(steps=31, seconds=60, cost=1)}, "max_steps"),
        ({"repo": "elsewhere"}, "code must be the name"),
        ({"brief": ""}, "brief"),
    ],
)
def test_a_form_the_jobs_file_would_not_take_says_why_in_its_words(
    changes: dict[str, object], words: str
) -> None:
    found = form_job(
        dataclasses.replace(FORM, **changes), ("notes", None), "UTC", LIMITS
    )
    assert isinstance(found, str) and found.startswith('jobs.toml: job "notes"')
    assert words in found, found
