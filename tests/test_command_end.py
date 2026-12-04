"""How a command's end is told: its code, its time, a cancel or a signal."""

import pytest

from lamplighter.adapters.git_workspace.command_end import ended
from lamplighter.ports import ExecResult, Failure


def result(**how: object) -> ExecResult:
    fields: dict[str, object] = {
        "exit_code": None,
        "signal": None,
        "output": b"one\ntwo\n",
        "overflowed": False,
        "timed_out": False,
        "cancelled": False,
    }
    return ExecResult(**{**fields, **how})  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("how", "told"),
    [
        ({"exit_code": 3}, "The save ended with 3."),
        ({"timed_out": True, "signal": 9}, "The save ran out of time."),
        ({"cancelled": True, "signal": 9}, "The save was cancelled."),
        ({"signal": 9}, "The save was ended by signal 9."),
    ],
)
def test_each_end_but_a_zero_is_unavailable_with_how_it_ended(
    how: dict[str, object], told: str
) -> None:
    found = ended(result(**how), "The save")
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == ("unavailable", told)
    assert found.detail == {"output": "one\ntwo"}


def test_an_end_with_zero_is_no_failure() -> None:
    assert ended(result(exit_code=0), "The save") is None
