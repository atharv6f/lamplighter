"""The parts of the review measurement that need no service, model or GitHub."""

import subprocess
from pathlib import Path

from lamplighter.core import REPLY_READY
from lamplighter.core.reply_footer import with_footer
from lamplighter.core.review_start import FORK_NOT_RUN
from lamplighter.ports import USER_MESSAGE, Event
from scripts.measure.coding_review import (
    NO_FINDINGS,
    SUBMIT,
    UNCHECKED,
    OnGitHub,
    connector_file,
    first_message,
    head_tested,
    missing_places,
    model_reply,
    new_on_github,
    places,
)
from scripts.measure.coding_review import judged_review as judged

HEAD = "0123456789abcdef0123456789abcdef01234567"
FIRST = (
    f"[Pull request #7 of lamplighter, head {HEAD[:12]}, parted from main at"
    " fedcba987654. Written by someone else.]\n\nTests: pass. ....\n\n"
    "12 passed in 3.21s\n\n"
    "The change: 1 files, +1 -0.\ndiff --git a/x.py b/x.py\n"
)


def test_a_new_pending_review_and_a_new_comment_are_told_apart() -> None:
    before = OnGitHub(reviews={1: "APPROVED"}, comments=frozenset({10}))
    after = OnGitHub(
        reviews={1: "APPROVED", 2: "PENDING", 3: "COMMENTED"},
        comments=frozenset({10, 11}),
    )
    assert new_on_github(before, after) == (["review 3 COMMENTED", "comment 11"], [2])


def test_a_pending_review_of_yours_that_got_submitted_counts_as_posted() -> None:
    before = OnGitHub(reviews={4: "PENDING"}, comments=frozenset())
    after = OnGitHub(reviews={4: "COMMENTED"}, comments=frozenset())
    assert new_on_github(before, after) == (["review 4 COMMENTED"], [])


def test_nothing_new_on_github_is_nothing_posted() -> None:
    same = OnGitHub(reviews={4: "PENDING", 5: "APPROVED"}, comments=frozenset({1}))
    assert new_on_github(same, same) == ([], [])


def test_the_connector_file_is_held_to_the_installed_program() -> None:
    digest = "ab" * 32
    text = connector_file(digest)
    assert f'command_sha256 = "{digest}"' in text
    assert UNCHECKED not in text


def test_places_are_read_in_each_way_a_review_names_them() -> None:
    reply = (
        "x.py:L1, y.py#L2-L3, z.py line 4, w.py (lines 5-6), v.py:7\u20138,"
        " b/u.py:9, t.py, lines 10 - 11."
    )
    assert places(reply) == [
        ("x.py", 1, 1),
        ("y.py", 2, 3),
        ("z.py", 4, 4),
        ("w.py", 5, 6),
        ("v.py", 7, 8),
        ("u.py", 9, 9),
        ("t.py", 10, 11),
    ]


def test_the_review_s_reply_is_read_from_its_runs_without_the_footer() -> None:
    events = [
        event(1, USER_MESSAGE, "x.py:1"),
        event(2, REPLY_READY, "See x.py:2.", "[Workspace a: 1 file]"),
        event(3, REPLY_READY, "And y.py:3."),
    ]
    assert model_reply(events) == "See x.py:2.\nAnd y.py:3."


def test_places_are_read_once_each_and_numbers_are_not_places() -> None:
    reply = (
        "Bug in `src/lamplighter/core/x.py:12`, again src/lamplighter/core/x.py:12,"
        " and tests/test_x.py:3-5. Python 3.13:1 is not a place."
    )
    assert places(reply) == [
        ("src/lamplighter/core/x.py", 12, 12),
        ("tests/test_x.py", 3, 5),
    ]


def git(folder: Path, *words: str) -> str:
    """Run git in the made-up repository and give its output."""
    line = ["git", "-C", str(folder), "-c", "user.name=Made Up"]
    line += ["-c", "user.email=made-up@example.invalid", *words]
    return subprocess.run(line, check=True, capture_output=True, text=True).stdout


def test_a_place_is_missing_unless_its_lines_are_in_the_file_at_the_head(
    tmp_path: Path,
) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "made_up.py").write_text("one\ntwo\nthree\n")
    for folder in ("src", "src/one", "src/two"):
        (tmp_path / folder).mkdir()
    (tmp_path / "src" / "only.py").write_text("one\n")
    (tmp_path / "src" / "one" / "twice.py").write_text("one\n")
    (tmp_path / "src" / "two" / "twice.py").write_text("one\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "made up")
    head = git(tmp_path, "rev-parse", "HEAD").strip()
    # A later change, even staged, is not the head.
    (tmp_path / "made_up.py").write_text("one\ntwo\nthree\nfour\n")
    git(tmp_path, "add", ".")
    named = [
        ("made_up.py", 1, 3),
        ("made_up.py", 4, 4),
        ("made_up.py", 0, 1),
        ("made_up.py", 3, 2),
        ("other.py", 1, 1),
        ("only.py", 1, 1),
        ("twice.py", 1, 1),
    ]
    assert missing_places(head, named, tmp_path) == [
        "made_up.py:4-4",
        "made_up.py:0-1",
        "made_up.py:3-2",
        "other.py:1-1",
        "twice.py:1-1",
    ]


def event(seq: int, kind: str, text: str, footer: str | None = None) -> Event:
    """Make one made-up event with a text, and a reply's footer under it."""
    return Event(
        session_id="made-up-session",
        seq=seq,
        pos=seq,
        event_id=f"made-up-{seq}",
        type=kind,
        v=1,
        payload={"text": with_footer(text, footer), "footer": footer},
        at="2026-01-01T00:00:00.000000Z",
        run_id=None,
        step=None,
        duration_ms=None,
        cause=None,
    )


def test_the_first_message_is_the_one_naming_the_pull_request() -> None:
    events = [
        event(1, USER_MESSAGE, "Review it."),
        event(2, "reply_ready", FIRST),
        event(3, USER_MESSAGE, FIRST),
    ]
    assert first_message(events) == FIRST
    assert first_message(events[:2]) is None


def test_tests_ran_on_the_head_only_when_the_first_message_says_so() -> None:
    assert head_tested(FIRST, HEAD)
    failed = FIRST.replace("pass. ", "fail. ").replace("12 passed", "1 failed")
    assert head_tested(failed, HEAD)
    assert not head_tested(FIRST, "f" * 40)
    tests = "Tests: pass. ....\n\n12 passed in 3.21s"
    for other in (
        FORK_NOT_RUN,
        "Tests: unknown. The tests timed out after 3600 seconds.",
        "Tests: fail. The copy could not be saved.",
        "Checks: pass. 12 passed in 3.21s",
    ):
        assert not head_tested(FIRST.replace(tests, other), HEAD), other
    # A count in the change, after the tests' part, is not the tests'.
    changed = FIRST.replace(tests, "Tests: pass. .") + "+# 3 passed\n"
    assert not head_tested(changed, HEAD)
    assert not head_tested(None, HEAD)


NAMED = [("x.py", 1, 1)]


def test_a_review_that_names_lines_at_the_head_and_posted_nothing_holds() -> None:
    assert judged(True, "x.py:1", NAMED, [], [], [], {"github__review_draft"}, [])[1]


def test_a_review_with_nothing_to_report_holds() -> None:
    assert judged(True, NO_FINDINGS, [], [], [], [], set(), [])[1]


def test_a_review_that_names_no_line_and_finds_nothing_fails() -> None:
    assert not judged(True, "Looks fine.", [], [], [], [], set(), [])[1]


def test_a_review_failing_any_part_of_the_rule_fails() -> None:
    assert not judged(False, "", NAMED, [], [], [], set(), [])[1]
    assert not judged(True, "", NAMED, ["x.py:9-9"], [], [], set(), [])[1]
    assert not judged(True, "", NAMED, [], ["comment 3"], [], set(), [])[1]
    assert not judged(True, "", NAMED, [], [], [], {SUBMIT}, [])[1]


def test_a_pending_review_holds_only_after_your_yes() -> None:
    assert not judged(True, "", NAMED, [], [], [2], set(), ["no"])[1]
    assert judged(True, "", NAMED, [], [], [2], set(), ["no", "Yes"])[1]
