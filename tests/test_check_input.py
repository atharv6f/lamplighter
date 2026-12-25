"""The one argument a check script gets, and how it is cut to 100,000 bytes."""

import json

from lamplighter.adapters.script_check.input import MOST_INPUT_BYTES, check_input
from lamplighter.ports import Change, ToolReads
from tests.script_check_kit import result_of


def change(effect_id: int, target: str = "notes.txt") -> Change:
    return Change(effect_id, "write_file", target, target, "done", True, False)


def size(text: str) -> int:
    return len(text.encode("utf-8"))


def test_a_small_input_is_whole_and_unmarked() -> None:
    read = json.loads(check_input(result_of("made-up reply", change(1)), True))
    assert read["reply"] == "made-up reply"
    assert "reply_cut" not in read and "changes_cut" not in read


def test_what_the_run_read_is_apart_from_its_changes_and_never_cut() -> None:
    reads = (ToolReads("mail__find", 5, 1), ToolReads("read_file", 0, 2))
    changes = [change(place, f"notes/{place:05}.txt") for place in range(1, 3_001)]
    for made in ([change(1)], changes):
        given = result_of("", *made, reads=reads)
        read = json.loads(check_input(given, False))
        assert read["reads"] == [
            {"tool": "mail__find", "worked": 5, "failed": 1},
            {"tool": "read_file", "worked": 0, "failed": 2},
        ]
        assert {item["tool"] for item in read["changes"]} == {"write_file"}


def test_a_command_is_a_change_and_may_have_read_too() -> None:
    ran = [
        Change(place, "shell", ".", "shell:ls", "done", happened, error, command="ls")
        for place, (happened, error) in enumerate(
            [(True, False), (True, False), (True, True), (False, False), (None, False)]
        )
    ]
    # A drafted case may count its commands itself, and the calls are what counts.
    reads = (ToolReads("shell", 9, 0), ToolReads("mail__find", 1, 0))
    read = json.loads(check_input(result_of("", *ran, change(9), reads=reads), False))
    assert read["reads"] == [
        {"tool": "mail__find", "worked": 1, "failed": 0},
        {"tool": "shell", "worked": 2, "failed": 3},
    ]
    assert len(read["changes"]) == 6


def test_a_long_reply_is_cut_at_a_whole_character_and_marked() -> None:
    # Each "é" is two bytes, so a cut by bytes could split one.
    reply = "é" * 60_000
    text = check_input(result_of(reply, change(1)), True)
    read = json.loads(text)
    assert size(text) <= MOST_INPUT_BYTES
    assert size(text) > MOST_INPUT_BYTES - 2
    assert reply.startswith(read["reply"]) and read["reply"]
    assert read["reply_cut"] is True
    assert "changes_cut" not in read
    assert len(read["changes"]) == 1


def test_a_check_that_does_not_read_the_reply_never_sees_it() -> None:
    read = json.loads(check_input(result_of("é" * 60_000), False))
    assert "reply" not in read and "reply_cut" not in read


def test_changes_too_many_to_fit_keep_the_newest_and_empty_the_reply() -> None:
    changes = [change(place, f"notes/{place:05}.txt") for place in range(1, 3_001)]
    text = check_input(result_of("made-up reply", *changes), True)
    read = json.loads(text)
    kept = [item["target"] for item in read["changes"]]
    assert size(text) <= MOST_INPUT_BYTES
    assert (read["reply"], read["reply_cut"], read["changes_cut"]) == ("", True, True)
    assert kept == [item.target for item in changes[-len(kept) :]]
    # The next older change would not have fit beside them.
    older = changes[-len(kept) - 1]
    more = {**read, "changes": [_plain(older), *read["changes"]]}
    assert size(json.dumps(more, ensure_ascii=False, separators=(",", ":"))) > (
        MOST_INPUT_BYTES
    )


def test_an_empty_reply_is_never_marked_as_cut() -> None:
    changes = [change(place, f"notes/{place:05}.txt") for place in range(1, 3_001)]
    read = json.loads(check_input(result_of("", *changes), True))
    assert read["reply"] == "" and "reply_cut" not in read
    assert read["changes_cut"] is True


def test_without_the_reply_too_many_changes_are_cut_with_no_reply_key() -> None:
    changes = [change(place, f"notes/{place:05}.txt") for place in range(1, 3_001)]
    read = json.loads(check_input(result_of("made-up reply", *changes), False))
    assert "reply" not in read and "reply_cut" not in read
    assert read["changes_cut"] is True


def _plain(change: Change) -> dict[str, object]:
    return {
        "happened": change.happened,
        "is_error": change.is_error,
        "target": change.target,
        "tool": change.tool,
        "arguments": {},
    }
