"""How deeply a parsed value is nested, counted without recursion."""

import pytest

from lamplighter.app.json_depth import deeper_than


def nested(levels: int) -> object:
    value: object = "made-up"
    for level in range(levels):
        value = [value] if level % 2 else {"inner": value}
    return value


@pytest.mark.parametrize(
    ("value", "depth"),
    [("made-up", 0), ([], 1), ({}, 1), ({"a": [1, {"b": 2}]}, 3), (nested(40), 40)],
)
def test_a_value_is_as_deep_as_its_deepest_list_or_table(
    value: object, depth: int
) -> None:
    assert not deeper_than(value, depth)
    assert depth == 0 or deeper_than(value, depth - 1)


def test_a_value_past_python_s_stack_is_measured_without_raising() -> None:
    assert deeper_than(nested(100_000), 32)
