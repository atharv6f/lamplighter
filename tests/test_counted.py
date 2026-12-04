"""A count with its noun, in the singular for one."""

from lamplighter.core import counted


def test_one_is_singular_and_any_other_count_is_plural() -> None:
    assert counted(1, "step") == "1 step"
    assert counted(0, "step") == "0 steps"
    assert counted(2, "step") == "2 steps"
