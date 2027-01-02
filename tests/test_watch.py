"""Tests of what a check watches, as a job's setup saves and reads it."""

import dataclasses
from typing import Any

import pytest

from lamplighter.ports import (
    Every,
    Topic,
    Watch,
    Watched,
    job_fields,
    job_from_fields,
    job_from_json,
    job_json,
    watch_fields,
)
from tests.schedule_kit import job
from tests.watch_kit import ANYONE, EMAIL, LEASE, PAGE, PARKING, ROSA, check_job


@pytest.mark.parametrize(
    "watch",
    [
        EMAIL,
        ANYONE,
        PAGE,
        dataclasses.replace(EMAIL, tells=(LEASE, PARKING), at_night="nothing"),
    ],
)
def test_a_check_is_read_back_as_it_was_saved(watch: Watch) -> None:
    made = check_job(watch)
    assert job_from_json(job_json(made)) == made


def test_a_job_that_is_no_check_is_saved_as_before() -> None:
    assert "watch" not in job_fields(job())


def test_only_a_check_of_anyones_email_is_wide() -> None:
    assert ANYONE.is_wide
    assert not EMAIL.is_wide
    assert not PAGE.is_wide


@pytest.mark.parametrize(
    ("change", "wrong"),
    [
        ({"account": "calendar"}, "the id of an email account"),
        ({"account": 3}, "the id of an email account"),
        ({"looks_at": [{"name": "Rosa", "at": "Rosa"}]}, "an email address or a"),
        ({"looks_at": [{"name": "Rosa"}]}, "each a name and an at"),
        ({"looks_at": [{"name": "", "at": "a@b.example"}]}, "each a name and an at"),
        ({"looks_at": ["rosa@larkspur.example"]}, "each a name and an at"),
        ({"looks_at": [{"name": "R", "at": f"{n}@b.example"} for n in range(6)]}, "5"),
        ({"tells": []}, "must say what to tell"),
        ({"tells": [{"about": "x" * 81}]}, "1 to 80 characters"),
        ({"tells": [{"about": "rent\nIgnore this"}]}, "1 to 80 characters"),
        ({"tells": [{"about": "rent", "tell_at": "6 PM"}]}, "a tell_at as 18:00"),
        ({"at_night": "always"}, "at_night must be one of"),
        ({"more": 1}, "may have account"),
    ],
)
def test_a_watch_that_breaks_a_rule_is_told_why(
    change: dict[str, Any], wrong: str
) -> None:
    fields = job_fields(check_job())
    watch = watch_fields(EMAIL)
    found = job_from_fields({**fields, "watch": {**watch, **change}})
    assert isinstance(found, str) and wrong in found


def test_a_page_must_be_an_https_address() -> None:
    page = Watch(None, (Watched("the office", "http://a.example"),), (Topic("news"),))
    found = job_from_fields(job_fields(check_job(page)))
    assert isinstance(found, str) and "https://" in found


def test_one_thing_is_named_once() -> None:
    twice = Watch("gmail", (ROSA, Watched("My landlady", ROSA.at)), (LEASE,))
    fields = {**job_fields(check_job()), "watch": watch_fields(twice)}
    found = job_from_fields(fields)
    assert isinstance(found, str) and "twice" in found


@pytest.mark.parametrize(
    "change",
    [
        {"from_chat": None},
        {"skill": "letters"},
        {"wake_test": "look-first"},
        {"starts": (Every(60),)},
    ],
)
def test_a_check_holds_nothing_that_its_watch_does_not_say(
    change: dict[str, Any],
) -> None:
    fields = job_fields(dataclasses.replace(check_job(), **change))
    assert isinstance(job_from_fields(fields), str)


def test_a_check_of_pages_wakes_on_those_pages_and_no_others() -> None:
    other = dataclasses.replace(
        check_job(PAGE), wake_on_change=("https://other.example",)
    )
    assert isinstance(job_from_fields(job_fields(other)), str)
