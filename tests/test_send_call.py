"""Where a call sends to, and all that it says there."""

import pytest

from lamplighter.core.send_call import place_in, text_in
from lamplighter.ports import JsonValue


@pytest.mark.parametrize(
    ("value", "place"),
    [("C1", "C1"), (["a@b.c"], "a@b.c"), (["a", "b"], None), ([], None), (3, None)],
)
def test_a_place_is_one_text_or_a_list_of_one(
    value: JsonValue, place: str | None
) -> None:
    assert place_in(value) == place


def test_a_call_says_all_its_texts_and_nothing_when_one_is_no_text() -> None:
    names = ("subject", "body")
    assert text_in({"subject": "Hi", "body": "Dune."}, names) == "Hi\nDune."
    assert text_in({"subject": 3, "body": "Dune."}, names) is None
    assert text_in({"body": "Dune."}, names) is None
