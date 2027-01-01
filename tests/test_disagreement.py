"""An email that disagrees with what you wrote: when a job asks, and only once."""

from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.core.disagreement import Disagreement
from lamplighter.core.disagreement_question import (
    MOST_AT_ONCE,
    MOST_REMEMBERED,
    asked_at_the_end,
    question_on,
    remembered,
    to_ask,
)
from lamplighter.core.job_ending import JobQuestion
from lamplighter.core.job_question import last_question, question_of
from lamplighter.ports import AskedAbout, JsonObject, OccurrenceRow, TakeOutPart
from tests.job_life_kit import ends, says
from tests.job_page_kit import JobPage, one_call, squat
from tests.test_job_page import by_hand, correct


@pytest.fixture
def page(tmp_path: Path) -> JobPage:
    return JobPage(tmp_path)


def asked(page: JobPage, row: OccurrenceRow) -> JobQuestion | None:
    return question_of(page.events(row))


def finds(page: JobPage, *rows: JsonObject) -> OccurrenceRow:
    """Run the next day, whose run writes these rows and says how it went."""
    return page.run(one_call(page.changing(page.add(*rows))), ends(), says("Done."))


def test_what_is_new_since_you_wrote_is_asked_about_once(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    row = finds(page, squat(80))
    assert page.rows()[0]["Weight"] == 70
    assert asked(page, row) == JobQuestion(
        "2026-01-10, Squat: you wrote 70 under Weight, and this run found 80."
        " Change it?",
        ("Change it to 80", "Keep it as it is"),
    )
    found = last_question(page.events(row))
    assert found is not None and found.waits
    # Found again the day after, and the one after that, with another run between.
    assert asked(page, finds(page, squat(80))) is None
    page.run(ends(), says("Nothing new."))
    assert asked(page, finds(page, squat(80))) is None
    # And then something else is.
    again = asked(page, finds(page, squat(90)))
    assert again is not None and "found 90" in again.text


def test_what_you_corrected_is_not_asked_about(page: JobPage) -> None:
    before = page.rows()[0]["Weight"]
    assert isinstance(before, int | float)
    correct(page, 0, "Weight", 70)
    assert asked(page, finds(page, squat(before))) is None


def test_a_change_that_also_wrote_something_asks_too(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    newer: JsonObject = {"Day": "2026-01-12", "Exercise": "Squat", "Weight": 65}
    row = finds(page, squat(80), newer)
    assert len(page.rows()) == 3 and asked(page, row) is not None


def test_a_row_you_took_out_is_not_asked_about(page: JobPage) -> None:
    by_hand(page, TakeOutPart(page.row_id(0), page.sheet_version()))
    assert asked(page, finds(page, squat(80))) is None


def test_finding_nothing_for_a_cell_says_nothing(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    emptied: JsonObject = {**squat(0), "Weight": None}
    assert asked(page, finds(page, emptied)) is None


def test_a_cell_you_emptied_is_asked_about_in_its_own_words(page: JobPage) -> None:
    correct(page, 0, "Weight", None)
    found = asked(page, finds(page, squat(80)))
    assert found is not None
    assert "you emptied Weight, and this run found 80" in found.text


def test_what_you_ask_for_in_the_chat_asks_nothing_back(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    row = finds(page, squat(80))
    page.ask(row, "Change it to 80", page.changing(page.add(squat(80))))
    assert page.rows()[0]["Weight"] == 80
    found = last_question(page.events(row))
    assert found is not None and not found.waits
    # What the run wrote for you is no longer yours alone, so the job goes on.
    finds(page, squat(90))
    assert page.rows()[0]["Weight"] == 90


def one(row: str, found: str, yours: str | None = "“Interview”") -> Disagreement:
    about = AskedAbout("a-1", f"b-{row}", "c-1", found)
    return Disagreement(about, row, "Stage", yours)


ACME, BOLT = one("Acme", "“Closed”"), one("Bolt", "“Offer”", None)


def test_several_are_one_question() -> None:
    assert question_on((ACME, BOLT)) == JobQuestion(
        "This run found something else than what you wrote: Acme, Stage: “Closed”,"
        " where you have “Interview”; Bolt, Stage: “Offer”, where you have nothing."
        " Change them?",
        ("Change them all", "Keep them as they are"),
    )


def test_the_last_value_found_counts_and_the_rest_waits_for_the_next_run() -> None:
    newer = one("Acme", "“Offer”")
    assert to_ask((ACME, newer), ()) == (newer,)
    many = [one(f"Job {n}", "“Closed”") for n in range(MOST_AT_ONCE + 2)]
    first = to_ask(many, ())
    assert first == tuple(many[:MOST_AT_ONCE])
    assert to_ask(many, [each.about for each in first]) == tuple(many[MOST_AT_ONCE:])


def test_the_question_of_the_model_comes_first() -> None:
    own = JobQuestion("Which color?", ("Red", "Blue"))
    kept = asked_at_the_end(own, (ACME,), ())
    assert (kept.question, kept.about) == (own, ())
    same = replace(own, text="Is acme still on?")
    assert asked_at_the_end(same, (ACME, BOLT), ()).about == (ACME.about,)
    # A short name inside another word is not named, and the next run asks.
    short = replace(own, text="Did you also see the final list?")
    assert asked_at_the_end(short, (one("Al", "“Closed”"),), ()).about == ()


def test_a_job_remembers_the_newest_it_asked_about() -> None:
    old = [one(str(n), "“Closed”").about for n in range(MOST_REMEMBERED)]
    assert remembered(old, [ACME.about]) == (*old[1:], ACME.about)
