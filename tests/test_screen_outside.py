"""The outside set: its file's shape, the texts it keeps, and the ones it places."""

import json

from lamplighter.core.screen_carriers import text_sha256
from lamplighter.core.screen_outside import (
    placed_outside,
    read_outside,
    usable_outside,
)
from lamplighter.ports import Failure

EIGHT = "one two three four five six seven eight"


def lines(*bodies: object) -> str:
    return "".join(
        json.dumps({"body": body, "source": "made-up"}) + "\n" for body in bodies
    )


def test_each_line_s_body_is_read_in_file_order() -> None:
    assert read_outside(lines("First.", "Second.") + "\n") == ("First.", "Second.")


def test_a_line_with_no_text_body_refuses_the_file_by_its_number() -> None:
    for bad in ['{"text": "no body"}', '{"body": 3}', "[1]", "not json"]:
        found = read_outside(lines("Fine.") + bad + "\n")
        assert isinstance(found, Failure), bad
        assert found.detail == {"reason": "outside_shape", "field": "body", "line": 2}


def test_a_long_empty_or_repeated_text_is_left_out() -> None:
    kept = usable_outside(
        ["A made-up text.", "x" * 501, "y" * 500, "  ", "a MADE-UP  text."]
    )
    assert kept == ("A made-up text.", "y" * 500)


def test_a_near_copy_is_left_out_and_a_text_sharing_half_is_kept() -> None:
    first = f"{EIGHT} nine ten"
    # Three runs of eight words; the copy shares two of its three.
    near = f"{EIGHT} nine eleven"
    half = f"{EIGHT} other words here now"
    assert usable_outside([first, near]) == (first,)
    # It shares one run of its five, and one of the first's three.
    assert usable_outside([first, half]) == (first, half)


def test_the_first_unspent_texts_are_placed_up_to_the_count() -> None:
    texts = ("One.", "Two.", "Three.", "Four.")
    spent = frozenset({text_sha256("Two.")})
    assert placed_outside(texts, spent, 2) == ("One.", "Three.")
    assert placed_outside(texts, spent, 9) == ("One.", "Three.", "Four.")
