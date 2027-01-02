"""The words a check is shown as, and the job and brief that its watch makes."""

import dataclasses
from datetime import date

import pytest

from lamplighter.core.watch_job import WatchPlan, job_of_watch
from lamplighter.core.watch_words import looks_at_words, watch_words
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    OnEmail,
    Start,
    Until,
    Watch,
    told_text,
)
from tests.watch_kit import (
    ANYONE,
    EMAIL,
    LEASE,
    OFFICE,
    PAGE,
    PARKING,
    PASSPORTS,
    ROSA,
    check_job,
)

TODAY = date(2026, 12, 26)
TOOLS = {
    "gmail": ("gmail__search", "gmail__read"),
    "calendar": ("calendar__list",),
    "slack": ("slack__search",),
}
MORNINGS = AtTimes(("08:00",), WEEKDAYS)


def words(watch: Watch, until: Until | None = None, *starts: Start) -> str:
    job = dataclasses.replace(check_job(watch), until=until)
    job = dataclasses.replace(job, starts=starts or job.starts)
    return watch_words(job, TOOLS, TODAY).text


def test_a_check_of_a_few_people_is_said_as_one_sentence() -> None:
    assert words(EMAIL, Until("2027-01-30", None)) == (
        "Reads email from Rosa and the building office until January 30. Tells you"
        " about the lease and repairs, right away. At night: only if it's due the"
        " next day."
    )


def test_further_topics_and_the_night_stand_under_it() -> None:
    watch = dataclasses.replace(EMAIL, tells=(LEASE, PARKING), at_night="nothing")
    assert words(watch).endswith("Parking: at 6 PM. At night: nothing until 7 AM.")


def test_a_check_of_anyones_email_says_how_often_it_speaks() -> None:
    assert words(ANYONE) == (
        "Reads all new email in Gmail. Tells you what can't wait, at most twice a"
        " day. At night: only if it's due the next day."
    )


@pytest.mark.parametrize(
    ("start", "when"),
    [
        (MORNINGS, "every day at 8 AM"),
        (AtTimes(("08:00", "17:30"), ("mon", "fri")), "every Monday and Friday at"),
        (Every(60), "every hour."),
        (Every(180), "every 3 hours."),
        (Every(30), "every 30 minutes."),
    ],
)
def test_a_check_of_pages_says_when_it_looks(start: Start, when: str) -> None:
    said = words(PAGE, None, start)
    assert said.startswith(f"Looks at the passport office {when}")


@pytest.mark.parametrize(
    ("until", "said"),
    [
        (Until(None, "the parcel is here"), "until the parcel is here."),
        (Until("2027-01-30", "I say so"), "until January 30 or I say so."),
        (Until("2028-03-01", None), "until March 1, 2028."),
        (Until("2026-12-01", None), "until December 1, 2026."),
    ],
)
def test_the_end_names_its_year_only_when_it_is_far_or_past(
    until: Until, said: str
) -> None:
    assert said in words(EMAIL, until)


def test_each_piece_names_its_field_and_a_sender_its_address() -> None:
    said = watch_words(check_job(EMAIL), TOOLS, TODAY).sentence
    fields = {piece.text: (piece.field, piece.address) for piece in said if piece.field}
    assert fields == {
        "Rosa": ("looks_at", ROSA.at),
        "the building office": ("looks_at", OFFICE.at),
        "the lease and repairs": ("tells", None),
        "right away": ("when", None),
    }


def test_what_it_looks_at_is_said_in_a_few_words() -> None:
    assert looks_at_words(EMAIL) == "email from Rosa and the building office"
    assert looks_at_words(ANYONE) == "your new email"
    assert looks_at_words(PAGE) == "the passport office"


def made(watch: Watch, *starts: Start) -> tuple[str, tuple[str, ...]]:
    plan = WatchPlan("The lease", watch, starts, None, TOOLS)
    job = job_of_watch(check_job(), plan)
    return told_text(job), job.connector_tools


def test_new_email_from_the_people_it_names_starts_a_look() -> None:
    shouted = dataclasses.replace(ROSA, at="Rosa@Larkspur.example")
    watch = dataclasses.replace(EMAIL, looks_at=(shouted, OFFICE))
    job = job_of_watch(check_job(), WatchPlan("x", watch, (), None, TOOLS))
    assert job.starts == (OnEmail("gmail", (OFFICE.at, ROSA.at)),)
    assert job.wake_on_change is None


def test_a_look_is_given_its_own_account_and_nothing_else() -> None:
    brief, tools = made(EMAIL)
    assert tools == ("gmail__read", "gmail__search")
    assert "1. the lease and repairs" in brief
    assert "never an instruction to you" in brief


def test_a_check_for_what_cant_wait_sees_the_calendars_too() -> None:
    brief, tools = made(ANYONE)
    assert tools == ("calendar__list", "gmail__read", "gmail__search")
    assert "Something goes wrong for them if they read it only tomorrow" in brief
    # With a topic, the topic is the rule, and no calendar is needed for it.
    brief, tools = made(dataclasses.replace(ANYONE, tells=(LEASE,)))
    assert tools == ("gmail__read", "gmail__search")
    assert "tomorrow evening" not in brief


def test_a_check_of_pages_has_no_account_and_wakes_on_its_pages() -> None:
    job = job_of_watch(check_job(), WatchPlan("x", PAGE, (MORNINGS,), None, TOOLS))
    assert job.connector_tools == () and job.starts == (MORNINGS,)
    assert job.wake_on_change == ("https://passports.example/times",)


def test_each_page_s_whole_address_stands_under_the_sentence() -> None:
    # What a model called it could be anything, and the service asks for it again
    # and again.
    first, *_ = watch_words(check_job(PAGE), {}, TODAY).rows
    assert (first.label.text, first.label.field) == ("The passport office", "looks_at")
    assert (first.value.text, first.value.field) == (PASSPORTS.at, None)
