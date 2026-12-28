"""Where a chat's traces are filed: its title and its folder, from the log."""

import asyncio

import pytest

from lamplighter.core.trace_places import TracePlaces
from lamplighter.ports import (
    Failure,
    JsonObject,
    TracePlace,
    side_log_id,
    sub_session_id,
)
from tests.projector_kit import BUSY, ListedLog
from tests.span_kit import MadeUpLog
from tests.trace_place_kit import ListedFolders

CHAT = "sess-a"
FOLDERS = {"f-1": "Travel", "f-2": "Work"}


def chat(**said: object) -> MadeUpLog:
    """Give a log of one chat that began with a message of these fields."""
    log = MadeUpLog()
    begun: JsonObject = {"channel": "mac", "conversation": CHAT, "parent": None}
    log.add(CHAT, None, "session_started", begun)
    log.add(CHAT, "run-1", "run_started", {"trigger": "message"})
    message = {"text": "Find a flight.", "outside": False, "channel": "mac", **said}
    log.add(CHAT, "run-1", "user_message", message)
    return log


def name_it(log: MadeUpLog, **keys: str | None) -> None:
    log.add(side_log_id(CHAT), None, "session_named", {"session": CHAT, **keys})


def place(log: MadeUpLog, folders: ListedFolders | None = None) -> TracePlace:
    places = TracePlaces(ListedLog(log.events), folders or ListedFolders(FOLDERS))
    found = asyncio.run(places.place_of(CHAT))
    assert isinstance(found, TracePlace), found
    return found


def test_a_chat_with_no_name_has_its_first_words_and_goes_to_chats() -> None:
    assert place(chat()) == TracePlace(CHAT, title="Find a flight.", folder="Chats")


def test_a_long_first_message_is_cut_and_its_lines_are_joined() -> None:
    title = place(chat(text="One\n\ntwo\tthree " + "x" * 200)).title
    assert title.startswith("One two three xxx")
    assert len(title) <= 80


def test_a_first_message_with_no_words_still_gives_a_title() -> None:
    assert place(chat(text=" \n ")).title == "Chat"


def test_the_name_you_gave_wins_and_taking_it_away_brings_the_words_back() -> None:
    log = chat()
    name_it(log, name="Lisbon")
    assert place(log).title == "Lisbon"
    name_it(log, name="Porto")
    assert place(log).title == "Porto"
    name_it(log, name=None)
    assert place(log).title == "Find a flight."


def test_a_filed_chat_goes_to_its_folder_by_the_name_the_folder_has_now() -> None:
    log, folders = chat(), ListedFolders(FOLDERS)
    name_it(log, folder="f-1")
    assert place(log, folders).folder == "Travel"
    folders.names["f-1"] = "Trips"
    assert place(log, folders).folder == "Trips"
    name_it(log, folder="f-2")
    assert place(log, folders).folder == "Work"
    name_it(log, folder=None)
    assert place(log, folders).folder == "Chats"


def test_a_folder_that_is_gone_is_no_folder() -> None:
    log = chat()
    name_it(log, folder="f-9")
    assert place(log).folder == "Chats"


def test_a_job_s_run_is_named_by_the_job_and_the_day_you_were_told() -> None:
    # Late in the evening in Los Angeles, where the UTC day is the next one.
    told = "Thursday 24 December 2026, 21:00, America/Los_Angeles"
    log = chat(job_id="morning-notes", told_time=told)
    assert place(log) == TracePlace(CHAT, "Morning notes, Dec 24", "Jobs")


def test_a_job_s_run_with_no_told_time_has_the_day_of_its_message() -> None:
    assert place(chat(job_id="morning-notes")).title == "Morning notes, Nov 26"


def test_a_job_s_run_you_named_and_filed_is_where_you_put_it() -> None:
    log = chat(job_id="morning-notes")
    name_it(log, name="The odd one", folder="f-2")
    assert place(log) == TracePlace(CHAT, "The odd one", "Work")


def test_a_chat_that_is_not_in_the_log_has_no_place() -> None:
    places = TracePlaces(ListedLog([]), ListedFolders())
    assert asyncio.run(places.place_of(CHAT)) is None


def test_a_helper_of_a_helper_is_part_of_the_chat() -> None:
    log = chat()
    first = sub_session_id(CHAT, 9)
    second = sub_session_id(first, 4)
    for child, parent in ((first, CHAT), (second, first)):
        started = {"channel": "sub_run", "parent": {"session_id": parent}}
        log.add(child, None, "session_started", started)
    places = TracePlaces(ListedLog(log.events), ListedFolders())
    for session in (CHAT, first, second):
        assert asyncio.run(places.chat_of(session)) == CHAT


def test_the_first_message_is_read_once_for_each_chat() -> None:
    log = ListedLog(chat().events)
    places = TracePlaces(log, ListedFolders())
    for _ in range(3):
        asyncio.run(places.place_of(CHAT))
    assert log.calls.count(f"log.read {CHAT} 0") == 1


@pytest.mark.parametrize("failing", ["log", "folders"])
def test_a_read_that_fails_is_given_back(failing: str) -> None:
    log, folders = chat(), ListedFolders(FOLDERS)
    name_it(log, folder="f-1")
    listed = ListedLog(log.events)
    if failing == "log":
        listed.fail_next_read(BUSY)
    else:
        folders.down = BUSY
    found = asyncio.run(TracePlaces(listed, folders).place_of(CHAT))
    assert isinstance(found, Failure) and found == BUSY
