"""The log a summary call reads: each side's text, each call and each result."""

from lamplighter.core.work_log import work_log
from lamplighter.ports import (
    Message,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)

LOOK = ToolCallPart(id="call_a", name="read_file", arguments={"path": "notes.txt"})


def test_each_text_call_and_result_is_a_block_in_order() -> None:
    log = work_log(
        (
            Message("user", (TextPart("Tidy the notes."),)),
            Message("assistant", (TextPart("Reading them."), LOOK)),
            Message("user", (ToolResultPart("call_a", "Buy milk.", is_error=False),)),
            Message("assistant", (TextPart("Done."),)),
        )
    )
    assert log == (
        "--- user ---\nTidy the notes.\n\n"
        "--- assistant ---\nReading them.\n\n"
        '[call read_file {"path": "notes.txt"}]\n\n'
        "--- result of read_file ---\nBuy milk.\n\n"
        "--- assistant ---\nDone."
    )


def test_a_failed_result_is_headed_as_an_error_of_its_call() -> None:
    log = work_log(
        (
            Message("assistant", (LOOK,)),
            Message(
                "user", (ToolResultPart("call_a", "No such file.", is_error=True),)
            ),
        )
    )
    assert log.endswith("--- error from read_file ---\nNo such file.")


def test_reasoning_is_left_out() -> None:
    thought = ReasoningPart("Maybe the notes are elsewhere.", "made-up", {"id": 1})
    log = work_log((Message("assistant", (thought, TextPart("Looking."))),))
    assert log == "--- assistant ---\nLooking."


def test_a_call_whose_arguments_did_not_parse_shows_them_as_written() -> None:
    broken = ToolCallPart(
        id="call_b",
        name="read_file",
        arguments=None,
        raw_arguments='{"path": "notes',
        parse_error="unterminated string",
    )
    log = work_log((Message("assistant", (broken,)),))
    assert log == '[call read_file {"path": "notes]'
