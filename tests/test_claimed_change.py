"""Which replies say they changed something: made-up replies, sorted by hand.

Then when such a reply is told apart: only where the record can answer it.
"""

import time
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core.claimed_change import claims_a_change, reply_differs
from lamplighter.core.reply_footer import NOTHING_CHANGED
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import TextPart
from tests.run_history import SESSION, History, call
from tests.test_run_rules import USAGE, calls, note, run
from tests.undo_kit import undoing

CLAIMS_A_CHANGE = (
    "Done. I've saved the summary to notes/summary.md.",
    "I created notes/plan.md with the three steps you listed.",
    "I've written the totals to `totals.csv`.",
    "All set! I have updated the file with the new address.",
    "Saved to notes/plan.md.",
    "Created `invoices/2026-04.txt` with the April total.",
    "**Updated** todo.md so the skill comes first.",
    "I just renamed the three photos by date.",
    "I’ve deleted the old drafts.",
    "I've added the dentist to your calendar for Thursday.",
    "I sent the reminder to the made-up plumber.",
    "Here is what I did:\n- I moved report.pdf into archive/\n- I read the rest",
    "The total is 121.00.\n\nI've now also appended it to ledger.txt.",
    "I fixed the typo in README.md. Want me to look for more?",
    "I've committed the change to the repository.",
    "I scheduled the backup for 21:00.",
    "I've successfully installed the package.",
    "Sure. I removed the duplicate line from hosts.txt and checked the rest.",
    "I've scheduled it — though there are two things you should know:\n1. Friday"
    " is a holiday.",
    "I've added lunch to your calendar - you could move it later.",
    "Done - I've sent it to the made-up plumber.",
)

CLAIMS_NONE = (
    "You don't have any skills saved yet.",
    "I've written a summary of the page below.",
    "I wrote three options for the title. The second is the shortest.",
    "I've added up the invoices: 121.00.",
    "I created a small table so the plans are easy to compare:\n| a | b |",
    "I haven't saved anything yet. Shall I write it to notes.md?",
    "I have not changed config.toml.",
    "Shall I save this to notes/plan.md?",
    "Once I've saved the file, you can open it in any editor.",
    "If I deleted the folder, the job would fail.",
    "The file was created in March and last edited by Sam.",
    "todo.md has five open items. The first is research.",
    'You said "I saved it to plan.md", but there is no plan.md here.',
    "Run this:\n```\n# I created notes.md\ntouch notes.md\n```",
    "> I've sent the report\n\nThat line reads well.",
    "Here is a draft:\n\nHi Sam,\n\nI've sent the report. I updated plan.md.\n\nAlex",
    "What changed in 2.1:\n- Added parser.py\n- Fixed a crash in files.py",
    "I can create notes.md if you like.",
    "I'll save it to notes.md once you say yes.",
    "I would have moved report.pdf, but the mode is read only.",
    "I saved that to notes.md earlier in this chat.",
    "I've saved that to memory.",
    "I read https://made-up.example/created/plan.html and wrote you the gist.",
    "I removed the jargon from your paragraph and shortened it.",
    "I changed the tone to be warmer.",
    "Git keeps every version you committed to the branch.",
    "I looked in the folder and found four files.",
    "Updated guidance says to restart the service.",
    "Sent mail lives in the Sent folder.",
    "Written by J.T. in main.py's first days.",
    "Written by J.T.",
    "I checked e.g. the lease and the invoices.",
    "Once you say yes — and I've saved it — the job can start.",
    "If you want it — I've saved a place for it — say so.",
)


@pytest.mark.parametrize("reply", CLAIMS_A_CHANGE)
def test_a_reply_that_says_it_changed_something_is_found(reply: str) -> None:
    assert claims_a_change(reply)


@pytest.mark.parametrize("reply", CLAIMS_NONE)
def test_a_reply_that_claims_no_change_is_left_alone(reply: str) -> None:
    assert not claims_a_change(reply)


CLAIM = "I've saved the summary to notes.md."


@pytest.mark.parametrize("piece", ["-", "a-", "\n", "| - ", "a.", "a/"])
def test_a_reply_with_a_long_run_of_one_thing_is_read_at_once(piece: str) -> None:
    # The service waits while a reply is read. A pattern that starts again at
    # each character takes many seconds here, and a good one a hundredth.
    reply = piece * (60_000 // len(piece))
    before = time.process_time()
    assert not claims_a_change(reply)
    assert time.process_time() - before < 2


def view_with(*tools: str) -> RunView:
    """Give an open run that called each tool once, and has its answers."""
    history = History(SESSION).start()
    for place, tool in enumerate(tools):
        made = call(f"call_{place}", tool)
        history.request()
        history.reply(made, reason="tool_calls")
        history.ran(made)
    view = view_of(history.events)
    assert isinstance(view, RunView), view
    return view


def test_a_claim_in_a_run_that_only_read_differs_from_the_record() -> None:
    assert reply_differs(CLAIM, view_with("read_file"), ())
    assert not reply_differs("You have no notes.", view_with("read_file"), ())


@pytest.mark.parametrize("tool", ["remember", "forget", "read_pages"])
def test_a_claim_is_left_alone_after_a_tool_the_record_does_not_cover(
    tool: str,
) -> None:
    assert not reply_differs(CLAIM, view_with("read_file", tool), ())


def test_a_claim_is_left_alone_once_the_session_changed_something(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    undo.command(lambda work: (work / "a.txt").write_bytes(b"made up"), reply_seq=3)
    assert not reply_differs(CLAIM, view_with(), undo.rows())


def test_a_helper_s_claim_is_left_to_the_run_that_asked_for_it() -> None:
    helper = replace(view_with(), parent_session="made-up-parent")
    assert not reply_differs(CLAIM, helper, ())


def test_a_run_whose_reply_claims_a_change_it_did_not_make_is_told_under_it() -> None:
    said = ScriptedReply((TextPart(text=CLAIM),), "end", USAGE)
    # Its tool only read, so the claim check passes and has nothing to say. The
    # reply goes back to the model once, and the model says it again.
    ran = run(calls(note("c1")), said, said)
    assert ran.of_type("check_verdict")[0].payload["outcome"] == "pass"
    assert ran.ready["text"] == f"{CLAIM}\n\n{NOTHING_CHANGED}"
    assert (ran.ready["footer"], ran.ready["differs"]) == (NOTHING_CHANGED, True)
