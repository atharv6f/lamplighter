"""Which session a request was for, by the text that began the session."""

from tests.invariants import InboxRow, Saved
from tests.run_history import inbound
from tests.service_table.world import sessions_by_text

CODE = "0401"
BRIEF = "[made-up-job] A made-up chore."


def test_a_text_said_again_in_another_session_names_the_one_it_began() -> None:
    # The code typed late begins a chat of its own; later the same code is
    # typed into a second chat that a job began. A request whose first text
    # is the code is the first chat's, never the second's.
    saved = Saved(
        events={},
        inbox=(
            InboxRow(inbound("1", CODE, "chat"), ("began-by-code", 1)),
            InboxRow(inbound("2", BRIEF, "job"), ("began-by-job", 1)),
            InboxRow(inbound("3", CODE, "job"), ("began-by-job", 9)),
        ),
    )
    assert sessions_by_text(saved) == {CODE: "began-by-code", BRIEF: "began-by-job"}


def test_a_text_said_again_names_the_session_it_began_in_either_inbox_order() -> None:
    saved = Saved(
        events={},
        inbox=(
            InboxRow(inbound("3", CODE, "job"), ("began-by-job", 9)),
            InboxRow(inbound("2", BRIEF, "job"), ("began-by-job", 1)),
            InboxRow(inbound("1", CODE, "chat"), ("began-by-code", 1)),
        ),
    )
    assert sessions_by_text(saved)[CODE] == "began-by-code"


def test_a_later_text_only_one_session_took_names_it() -> None:
    # A repair's brief begins a run, not its session, and is its own text.
    saved = Saved(
        events={},
        inbox=(
            InboxRow(inbound("1", BRIEF, "job"), ("job", 1)),
            InboxRow(inbound("2", "[Repair] Do it again.", "job"), ("job", 7)),
            InboxRow(inbound("3", "Waiting.", "job"), None),
        ),
    )
    assert sessions_by_text(saved) == {BRIEF: "job", "[Repair] Do it again.": "job"}
