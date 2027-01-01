"""A button on a page proposes one change in an account, and you are asked about it.

The press, the run of the call and the reads work on one real store. The apps are
made-up tools.
"""

import dataclasses
import json
from itertools import count
from pathlib import Path

import pytest

from lamplighter.app.kept_things import KeptThings
from lamplighter.core.artifact_tabs import Tab, tab_part, tabs_of, with_first_tab
from lamplighter.core.event_types import APPROVAL_ASKED
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import FIRST, LAST, AddPart, ArtifactAt, Failure
from tests.artifact_kit import ARTIFACT, change
from tests.link.act_kit import refused
from tests.link.test_artifact_sends import (
    GMAIL,
    LEE,
    NOTION,
    Desk,
    desk,
    desk_with,
    word,
)
from tests.link.test_manage_sessions import chats_bench, run
from tests.page_kit import make_page

NOTES = Tab("p-0000000000b1", "Notes", "document")
EMAIL = json.dumps({"to": [LEE], "subject": "Picnic", "text": "See you at noon."})


@pytest.fixture
def page(tmp_path: Path) -> Desk:
    """Give a desk whose artifact is a page, with Gmail connected."""
    bench = chats_bench(tmp_path)
    stores = bench.context.own.get(KeptThings).artifacts
    make_page(stores.store, stores.library, "<p>Picnic</p>", title="Picnic page")
    return desk_with(bench, word, (GMAIL,), tools={"gmail": "send_email"})


def test_you_are_asked_first_and_your_yes_does_it(page: Desk) -> None:
    session = page.sent("gmail", what=EMAIL)
    assert page.apps.done == []
    (asking,) = page.shown()
    assert (asking.state, asking.account, asking.place) == ("asking", "gmail", "gmail")
    page.answers(session, "yes")
    email = {"to": [LEE], "subject": "Picnic", "body": "See you at noon."}
    assert page.apps.done == [("gmail__send_email", email)]
    assert page.shown()[0].state == "sent"


def test_your_no_does_nothing(page: Desk) -> None:
    page.answers(page.sent("gmail", what=EMAIL), "no")
    assert page.apps.done == [] and page.shown()[0].state == "not_sent"


def test_its_words_count_as_outside_and_get_no_always(page: Desk) -> None:
    events = run(page.loop.events(page.sent("gmail", what=EMAIL)))
    assert any(map(holds_outside_text, events))
    (asked,) = [each for each in events if each.type == APPROVAL_ASKED]
    assert asked.payload.get("always") is None


def test_a_page_asks_about_one_thing_at_a_time(page: Desk) -> None:
    session = page.sent("gmail", what=EMAIL)
    refused(page.presses("gmail", what=EMAIL), "run_open")
    page.answers(session, "no")
    page.sent("gmail", what=EMAIL)
    assert len(page.shown()) == 2


def test_a_second_one_waits_also_before_the_first_is_taken_up(page: Desk) -> None:
    assert isinstance(page.presses("gmail", what=EMAIL), dict)
    refused(page.presses("gmail", what=EMAIL), "run_open")


def test_a_page_says_all_in_its_form_and_picks_no_account(page: Desk) -> None:
    refused(page.presses("gmail", what=EMAIL, account="gmail"), "bad_request")
    refused(page.presses("gmail", what=EMAIL, people=(LEE,)), "bad_request")
    refused(page.presses("gmail", people=(LEE,)), "bad_request")
    refused(page.presses("google_drive", what=EMAIL), "bad_change")
    assert page.shown() == ()


def test_a_form_that_is_not_whole_is_refused_with_why(page: Desk) -> None:
    answer = page.presses("gmail", what='{"to": []}')
    refused(answer, "bad_change")
    assert "gmail needs to" in str(answer)


def test_without_the_account_or_with_all_kept_here_nothing_starts(page: Desk) -> None:
    form = json.dumps({"title": "Plan", "text": "Bread"})
    refused(page.presses("notion", what=form), "no_account")
    held = page.context.settings.held
    held.put(dataclasses.replace(held.get(), keep_here=True))
    refused(page.presses("gmail", what=EMAIL), "all_kept_here")


def test_only_a_page_proposes(tmp_path: Path) -> None:
    document = desk(tmp_path, GMAIL, NOTION)
    refused(document.presses("gmail", what=EMAIL), "bad_request")
    for place in ("calendar", "slack"):
        refused(document.presses(place), "no_such")


def gets_tabs(page: Desk) -> str:
    """Put the page in its first tab, add one with notes, and give the first's id."""
    stores = page.bench.context.own.get(KeptThings).artifacts
    now = run(stores.library.get(ARTIFACT))
    assert isinstance(now, ArtifactAt)
    ids = count(0xA1)
    first = with_first_tab(now, lambda: f"p-{next(ids):012x}")
    words = {"runs": [{"text": "Bring bread."}]}
    line = AddPart("p-0000000000b2", "text", NOTES.part_id, FIRST, words)
    saved = run(stores.store.save(change(*first, tab_part(NOTES, LAST), line)))
    assert not isinstance(saved, Failure), saved
    now = run(stores.library.get(ARTIFACT))
    assert isinstance(now, ArtifactAt)
    return tabs_of(now)[0].part_id


def test_a_page_in_a_tab_proposes_and_the_notes_beside_it_do_not(page: Desk) -> None:
    its = gets_tabs(page)
    refused(page.presses("gmail", what=EMAIL, version=2), "no_such")
    notes = page.presses("gmail", what=EMAIL, version=2, tab=NOTES.part_id)
    refused(notes, "bad_request")
    session = page.sent("gmail", what=EMAIL, version=2, tab=its)
    assert page.shown()[0].tab == its
    page.answers(session, "yes")
    assert [name for name, _ in page.apps.done] == ["gmail__send_email"]


def test_a_newer_copy_of_another_tab_hides_no_open_question(page: Desk) -> None:
    its = gets_tabs(page)
    page.sent("gmail", what=EMAIL, version=2, tab=its)
    copy = page.presses("word", version=2, tab=NOTES.part_id)
    assert isinstance(copy, dict) and page.shown()[0].place == "word"
    refused(page.presses("gmail", what=EMAIL, version=2, tab=its), "run_open")


def test_a_question_from_before_the_tabs_still_counts(page: Desk) -> None:
    page.sent("gmail", what=EMAIL)
    its = gets_tabs(page)
    refused(page.presses("gmail", what=EMAIL, version=2, tab=its), "run_open")
