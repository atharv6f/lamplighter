"""What a message to you looks like on Telegram: lengths, parts, stamps, questions."""

import dataclasses
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.telegram.text import (
    FILE_LINE,
    MOST_FIRST_UNITS,
    MOST_UNITS,
    REPEAT_LINE,
    parts_of,
    question_of,
    stamp_line,
    units,
    with_repeat_line,
)
from lamplighter.core.question import MOST_SUMMARY_CHARS
from lamplighter.ports import ApprovalAsk, CodeReason, Stamp, approval_code

# A zone 13 h 45 min ahead of UTC in November, so dates often differ.
ZONE = ZoneInfo("Pacific/Chatham")
TODAY = date(2026, 11, 27)
APPROVAL = "0123456789abcdef"


def test_a_length_is_counted_in_utf16_units() -> None:
    assert units("") == 0
    assert units("abc") == 3
    assert units("é") == 1
    assert units("😀") == 2
    assert units("a😀b") == 4


def test_a_short_text_is_one_message_with_its_stamp_after_an_empty_line() -> None:
    parts = parts_of("The kettle is on.", "(seen 9:00 AM)")
    assert parts.message == "The kettle is on.\n\n(seen 9:00 AM)"
    assert parts.file_text is None


def test_a_text_with_no_stamp_is_sent_as_it_is() -> None:
    assert parts_of("The kettle is on.", None).message == "The kettle is on."


def test_a_text_that_fills_the_message_exactly_is_not_split() -> None:
    stamp = "(seen 9:00 AM)"
    text = "a" * (MOST_UNITS - units(stamp) - 2)
    parts = parts_of(text, stamp)
    assert units(parts.message) == MOST_UNITS and parts.file_text is None
    longer = parts_of(text + "a", stamp)
    assert longer.file_text == text + "a"


def test_a_text_too_long_only_in_utf16_units_is_split() -> None:
    text = "😀" * 2100
    assert len(text) < MOST_UNITS < units(text)
    assert parts_of(text, None).file_text == text


def test_a_long_text_is_cut_at_the_last_empty_line_before_the_limit() -> None:
    first = "a" * 2000
    second = "b" * 1400
    third = "c" * 3000
    text = f"{first}\n\n{second}\n\n{third}"
    parts = parts_of(text, "(seen 9:00 AM)")
    assert parts.message == f"{first}\n\n{second}\n\n{FILE_LINE}\n\n(seen 9:00 AM)"
    assert parts.file_text == text


def test_an_empty_line_starting_just_before_the_limit_is_a_place_to_cut() -> None:
    before = "a" * (MOST_FIRST_UNITS - 1)
    text = f"{before}\n\n" + "b" * 5000
    assert parts_of(text, None).message == f"{before}\n\n{FILE_LINE}"
    at_limit = "a" * MOST_FIRST_UNITS
    text = f"{at_limit}\n\n" + "b" * 5000
    assert parts_of(text, None).message == f"{at_limit}\n\n{FILE_LINE}"
    past = "a" * (MOST_FIRST_UNITS + 1)
    text = f"{past}\n\n" + "b" * 5000
    assert parts_of(text, None).message == f"{'a' * MOST_FIRST_UNITS}\n\n{FILE_LINE}"


def test_a_long_text_with_no_empty_line_is_cut_on_a_whole_character() -> None:
    text = "a" * (MOST_FIRST_UNITS - 1) + "😀" * 600
    parts = parts_of(text, None)
    assert parts.message == "a" * (MOST_FIRST_UNITS - 1) + f"\n\n{FILE_LINE}"
    assert parts.file_text == text


def test_a_text_that_starts_with_an_empty_line_still_has_a_first_part() -> None:
    text = "\n\n" + "a" * 5000
    first = parts_of(text, None).message.removesuffix(f"\n\n{FILE_LINE}")
    assert units(first) == MOST_FIRST_UNITS


def test_the_first_part_with_its_lines_always_fits_one_message() -> None:
    stamp = "(job made-up-job, due Nov 26, 7:00 AM, ran Nov 26, 9:30 AM as a catch-up)"
    for text in ["😀" * 5000, "a\n\n" * 3000, "a" * 9000]:
        assert units(parts_of(text, stamp).message) <= MOST_UNITS


def test_a_repeat_is_said_on_its_first_line() -> None:
    assert with_repeat_line("Hi.", True) == f"{REPEAT_LINE}\nHi."
    assert with_repeat_line("Hi.", False) == "Hi."


@pytest.mark.parametrize(
    ("seen_at", "line"),
    [
        ("2026-11-26T20:00:00.000Z", "(seen 9:45 AM)"),
        ("2026-11-26T20:05:00.000Z", "(seen 9:50 AM)"),
        ("2026-11-26T20:05:01.000Z", "(seen 9:50 AM, 5 min after you sent it)"),
        ("2026-11-26T21:04:59.000Z", "(seen 10:49 AM, 1 h 4 min after you sent it)"),
        (
            "2026-11-28T20:00:00.000Z",
            "(seen Nov 29, 9:45 AM, 48 h 0 min after you sent it)",
        ),
    ],
)
def test_a_stamp_says_when_your_message_was_seen(seen_at: str, line: str) -> None:
    stamp = Stamp(
        sent_at="2026-11-26T20:00:00.000Z", seen_at=seen_at, job_id=None, catch_up=False
    )
    assert stamp_line(stamp, ZONE, TODAY) == line


def test_a_stamp_of_a_job_says_when_it_was_due_and_when_a_catch_up_ran() -> None:
    on_time = Stamp(
        sent_at="2026-11-26T20:00:00.000Z",
        seen_at="2026-11-26T20:00:03.000Z",
        job_id="made-up-job",
        catch_up=False,
    )
    assert stamp_line(on_time, ZONE, TODAY) == "(job made-up-job, due 9:45 AM)"
    late = Stamp(
        sent_at="2026-11-26T08:00:00.000Z",
        seen_at="2026-11-26T20:30:00.000Z",
        job_id="made-up-job",
        catch_up=True,
    )
    assert stamp_line(late, ZONE, TODAY) == (
        "(job made-up-job, due Nov 26, 9:45 PM, ran 10:15 AM as a catch-up)"
    )


def ask(summary: str, needs_code: bool = False) -> ApprovalAsk:
    return ApprovalAsk(
        approval_id=APPROVAL,
        summary=summary,
        code_reason="cannot_undo" if needs_code else None,
        expires_at="2026-11-26T21:00:00.000Z",
    )


def test_a_question_has_yes_and_no_buttons() -> None:
    question = question_of(ask("Run a made-up command?"), False, ZONE, TODAY)
    assert question.text == (
        "Run a made-up command?\nPress Yes to run it once, or No. A message you"
        " send sets it aside. Answer by 10:45 AM."
    )
    assert question.buttons == {
        "inline_keyboard": [
            [
                {"text": "Yes", "callback_data": f"y:{APPROVAL}"},
                {"text": "No", "callback_data": f"n:{APPROVAL}"},
            ]
        ]
    }
    assert question.entities == ()


WHYS: list[tuple[CodeReason, str]] = [
    ("cannot_undo", "This cannot be undone"),
    ("outside_text", "This session has read text from outside"),
    (
        "standing_change",
        "This outlasts this session: a job, skill or open folder",
    ),
    ("others_see", "Someone else will see this"),
]


@pytest.mark.parametrize(("reason", "why"), WHYS)
def test_a_question_that_needs_the_code_says_why_and_has_only_no(
    reason: CodeReason, why: str
) -> None:
    asked = ApprovalAsk(
        approval_id=APPROVAL,
        summary="Delete a made-up file?",
        code_reason=reason,
        expires_at="2026-11-27T21:00:00.000Z",
    )
    question = question_of(asked, False, ZONE, TODAY)
    assert question.text == (
        f"Delete a made-up file?\n{why}. To run it once, type"
        f" {approval_code(APPROVAL)}. Press No to refuse. Any other message sets"
        " it aside. Answer by Nov 28, 10:45 AM."
    )
    assert question.buttons == {
        "inline_keyboard": [[{"text": "No", "callback_data": f"n:{APPROVAL}"}]]
    }


def test_a_question_only_the_mac_says_yes_to_shows_no_code() -> None:
    asked = ApprovalAsk(
        approval_id=APPROVAL,
        summary="Set up a made-up job?",
        code_reason="standing_change",
        expires_at="2026-11-27T21:00:00.000Z",
        only_on_mac=True,
    )
    question = question_of(asked, False, ZONE, TODAY)
    assert "Say yes to it in the app on your Mac." in question.text
    assert approval_code(APPROVAL) not in question.text
    assert question.buttons == {
        "inline_keyboard": [[{"text": "No", "callback_data": f"n:{APPROVAL}"}]]
    }


def test_the_argument_lines_of_a_question_are_in_one_pre_entity() -> None:
    summary = "Fetch a page 😀?\nurl: https://example.com/made-up\nmethod: GET"
    question = question_of(ask(summary), True, ZONE, TODAY)
    arguments = "url: https://example.com/made-up\nmethod: GET"
    assert question.text.startswith(f"{REPEAT_LINE}\n{summary}\n")
    (entity,) = question.entities
    offset = units(f"{REPEAT_LINE}\nFetch a page 😀?\n")
    assert entity == {"type": "pre", "offset": offset, "length": units(arguments)}
    encoded = question.text.encode("utf-16-le")
    shown = encoded[offset * 2 : (offset + units(arguments)) * 2].decode("utf-16-le")
    assert shown == arguments


@pytest.mark.parametrize("reason", [reason for reason, _ in WHYS])
def test_a_question_of_the_longest_summary_is_one_message(reason: CodeReason) -> None:
    # The longest summary the run asks, with the repeat line, a closing
    # date and the longest way to answer.
    asked = ApprovalAsk(
        approval_id=APPROVAL,
        summary="x" * MOST_SUMMARY_CHARS,
        code_reason=reason,
        expires_at="2026-11-27T21:00:00.000Z",
    )
    assert units(question_of(asked, True, ZONE, TODAY).text) <= MOST_UNITS


def test_a_question_with_a_cut_text_is_answered_on_the_mac() -> None:
    cut = dataclasses.replace(ask("Send a made-up email?"), only_on_mac=True)
    shown = question_of(cut, False, ZONE, TODAY)
    assert shown.text == (
        "Send a made-up email?\nIt has more text than fits here. Say yes to it in the"
        " app on your Mac. Press No to refuse. A message you send sets it aside."
        " Answer by 10:45 AM."
    )
    assert shown.buttons == {
        "inline_keyboard": [[{"text": "No", "callback_data": f"n:{APPROVAL}"}]]
    }


def test_a_childs_question_does_not_say_a_message_sets_it_aside() -> None:
    plain = dataclasses.replace(ask("Open a made-up page?"), message_sets_aside=False)
    assert question_of(plain, False, ZONE, TODAY).text == (
        "Open a made-up page?\nPress Yes to run it once, or No. Answer by 10:45 AM."
    )
    coded = dataclasses.replace(plain, code_reason="outside_text")
    assert question_of(coded, False, ZONE, TODAY).text == (
        "Open a made-up page?\nThis session has read text from outside. To run it"
        f" once, type {approval_code(APPROVAL)}. Press No to refuse. Answer by"
        " 10:45 AM."
    )
