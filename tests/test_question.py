"""The question you see: its summary, its escapes, its limit and its notices."""

import re
from dataclasses import replace

import pytest

from lamplighter.core.account_picks import SavedPick
from lamplighter.core.policy import (
    NO_RULE,
    READER_CHANGE,
    STANDING_CHANGE,
    TAINTED_OUTWARD,
    TAINTED_STANDING,
    Decision,
)
from lamplighter.core.question import (
    Summary,
    closed_text,
    escaped,
    minute_text,
    question_text,
    set_aside_text,
    stays_open_text,
    summary_of,
    summary_within,
)
from lamplighter.ports import Action, JsonObject
from tests.test_policy import action

AT = "2026-11-28T09:14:59.999Z"
NO_RULE_ASK = Decision("ask", NO_RULE, "no rule allows it")


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("plain text, 100% ASCII!", "plain text, 100% ASCII!"),
        ("a\\b", "a\\\\b"),
        ("one\ntwo\tthree\rfour", "one\\ntwo\\tthree\\rfour"),
        ("a b", "a b"),
        ("a  b", "a \\x20b"),
        ("a    b", "a \\x20\\x20\\x20b"),
        ("  lead", " \\x20lead"),
        ("\x00\x1b[2J\x7f", "\\x00\\x1b[2J\\x7f"),
        ("caf\u00e9", "caf\\xe9"),
        ("\u0080\u009f\u00a0\u00ff", "\\x80\\x9f\\xa0\\xff"),
        ("ex\u03bfmple.com", "ex\\u03bfmple.com"),
        ("a\u202eb\u2066c\u200fd", "a\\u202eb\\u2066c\\u200fd"),
        ("line\u2028sep", "line\\u2028sep"),
        ("\ufeffbom", "\\ufeffbom"),
        ("emoji \U0001f600", "emoji \\U0001f600"),
        ("\U000e0041", "\\U000e0041"),
    ],
)
def test_every_character_outside_printable_ascii_is_escaped(
    text: str, shown: str
) -> None:
    assert escaped(text) == shown


def test_what_is_shown_is_always_one_line_of_printable_ascii() -> None:
    every = "".join(chr(point) for point in range(0x11_0000) if point % 7 == 0)
    shown = escaped(every)
    assert all(0x20 <= ord(char) <= 0x7E for char in shown)
    assert "  " not in shown


def test_the_summary_shows_every_argument_sorted_and_escaped() -> None:
    arguments = {"timeout_s": 30, "command": "rm  notes.md\r", "a\nb": True}
    summary = summary_of("shell", "irreversible", False, arguments, NO_RULE_ASK, None)
    assert summary == (
        "shell asks for your yes: a change that cannot be undone. No rule allows it.\n"
        "  a\\nb: true\n"
        "  command: rm \\x20notes.md\\r\n"
        "  timeout_s: 30"
    )


@pytest.mark.parametrize(
    ("action_class", "outward", "words"),
    [
        ("read", False, "a read"),
        ("read", True, "a read that sends something off this Mac"),
        ("reversible_write", False, "a change that can be undone"),
        ("compensable", False, "a change that can be made up for"),
        ("irreversible", False, "a change that cannot be undone"),
        ("external_message", True, "a message to someone"),
    ],
)
def test_the_class_words(action_class: str, outward: bool, words: str) -> None:
    summary = summary_of("t", action_class, outward, {}, NO_RULE_ASK, None)  # type: ignore[arg-type]
    assert summary == f"t asks for your yes: {words}. No rule allows it."


@pytest.mark.parametrize(
    ("decision", "why"),
    [
        (
            Decision(
                "ask",
                TAINTED_OUTWARD,
                "this session has read text from outside, and others can see"
                " what this call sends",
            ),
            "This session has read text from outside.",
        ),
        (
            Decision(
                "ask",
                TAINTED_STANDING,
                "this session has read text from outside, and this call sets up"
                " or changes a job, a skill or a folder of this Mac",
            ),
            "This session has read text from outside, and this sets up or changes"
            " a job, a skill or a folder of this Mac.",
        ),
        (
            Decision(
                "ask",
                STANDING_CHANGE,
                "a job, skill or open folder outlasts this session, so it always asks",
            ),
            "A job, skill or open folder outlasts this session, so it always asks.",
        ),
        (
            Decision(
                "ask",
                READER_CHANGE,
                "a reader asks before each step that can act as you",
            ),
            "A reader asks before each step that can act as you.",
        ),
        (NO_RULE_ASK, "No rule allows it."),
        (Decision("ask", "push", "rule push"), "The rule push asks for it."),
        (
            Decision(
                "ask",
                "no_rm",
                "the line cannot be read for sure, and rule no_rm may match it",
            ),
            "The line cannot be read for sure, and the rule no_rm may match it.",
        ),
    ],
)
def test_each_reason(decision: Decision, why: str) -> None:
    summary = summary_of("shell", "irreversible", False, {}, decision, None)
    assert summary.endswith(f"cannot be undone. {why}")


def test_values_that_are_not_text_are_shown_as_saved_json() -> None:
    arguments = {"f": 1.5, "n": None, "o": {"b": [1, "x"]}}
    summary = summary_of("t", "read", False, arguments, NO_RULE_ASK, None)
    assert summary.splitlines()[1:] == [
        "  f: 1.5",
        "  n: null",
        '  o: {"b":[1,"x"]}',
    ]


def test_the_question_and_its_closing_time() -> None:
    summary = "web_fetch asks for your yes: a read. No rule allows it."
    assert minute_text(AT) == "2026-11-28 09:14"
    assert question_text(summary, AT) == (
        f"{summary}\nType yes to run it once, or no. Anything else you type sets it"
        " aside. It closes at 2026-11-28 09:14 UTC."
    )


def test_the_notices() -> None:
    assert closed_text("shell", AT) == (
        "The question for shell closed at 2026-11-28 09:14 UTC with no answer."
        " Nothing ran."
    )
    assert set_aside_text("shell") == (
        "Your message set the question for shell aside. Nothing ran."
    )
    assert stays_open_text(AT) == (
        "[The question stays open until 2026-11-28 09:14 UTC. Carry on this session"
        " to answer it.]"
    )


PICK = SavedPick(
    call_id="c1",
    account="gmail2",
    service="gmail",
    app="Gmail",
    name="Work\nYou named it",
    address="jo@halyard.example",
    rule="people",
    several=True,
    asked_as="c1",
)


def test_the_summary_says_which_of_your_accounts_and_why() -> None:
    def said(pick: SavedPick) -> str:
        return summary_of("t", "read", False, {"q": "tide"}, NO_RULE_ASK, pick)

    assert said(PICK).splitlines()[1:] == [
        "In Gmail: Work\\nYou named it (jo@halyard.example), since you last wrote to"
        " them from it.",
        "  q: tide",
    ]
    # A job's own tool was given to it, which is no choice to explain.
    given = replace(PICK, name="Work", address=None, rule="given")
    assert said(given).splitlines()[1] == "In Gmail: Work."
    # With one account of the app there is nothing to say.
    assert said(replace(PICK, several=False)).splitlines()[1:] == ["  q: tide"]


def email(body: str, **more: str) -> Action:
    arguments: JsonObject = {"to": "mira@example.com", "body": body, **more}
    return action("s__send", "external_message", "s", True, arguments)


def test_a_summary_that_fits_is_shown_whole() -> None:
    call = email("Hello")
    shown = summary_within(400, call, NO_RULE_ASK, None)
    whole = summary_of(
        call.tool, call.action_class, call.outward, call.args, NO_RULE_ASK, None
    )
    assert shown == Summary(whole, whole=True)
    assert summary_within(len(whole), call, NO_RULE_ASK, None).whole
    assert not summary_within(len(whole) - 1, email("x" * 400), NO_RULE_ASK, None).whole


@pytest.mark.parametrize("size", [3_300, 3_400, 5_000, 60_000])
def test_a_long_text_is_cut_and_says_how_much_is_missing(size: int) -> None:
    shown = summary_within(3_500, email("x" * size), NO_RULE_ASK, None)
    if shown.whole:
        assert "more characters" not in shown.text
        return
    assert 3_300 < len(shown.text) <= 3_500
    assert "  to: mira@example.com" in shown.text
    found = re.search(
        r"body: (x+) \[(\d+) more characters. The app on your Mac shows them\]",
        shown.text,
    )
    assert found is not None
    assert len(found[1]) + int(found[2]) == size


def test_two_long_texts_are_both_cut_where_one_is_not_enough() -> None:
    shown = summary_within(900, email("x" * 2_000, html="y" * 1_500), NO_RULE_ASK, None)
    assert len(shown.text) <= 900 and shown.text.count("more characters") == 2


def test_the_longest_text_is_cut_first_and_a_shorter_one_stays_whole() -> None:
    subject = "s" * 600
    call = email("x" * 5_000, a_subject=subject)
    shown = summary_within(3_500, call, NO_RULE_ASK, None)
    assert subject in shown.text and shown.text.count("more characters") == 1


def test_what_is_long_for_another_reason_stays_too_long() -> None:
    many = {f"field{n}": "x" * 40 for n in range(50)}
    shown = summary_within(900, email("Hello", **many), NO_RULE_ASK, None)
    assert len(shown.text) > 900
