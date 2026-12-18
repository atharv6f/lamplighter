"""Each capability's own parts are found by their type, once each."""

from dataclasses import dataclass

import pytest

from lamplighter.app.link import OwnParts


@dataclass(frozen=True)
class _Memory:
    folder: str


@dataclass(frozen=True)
class _Phone:
    paired: bool


def test_each_part_is_found_by_its_type() -> None:
    memory, phone = _Memory("made-up"), _Phone(paired=True)
    own = OwnParts((memory, phone))
    assert own.get(_Memory) is memory
    assert own.get(_Phone) is phone
    assert own.find(_Phone) is phone


def test_a_part_no_wire_gave_is_a_bug_to_get_and_nothing_to_find() -> None:
    own = OwnParts((_Memory("made-up"),))
    with pytest.raises(LookupError, match="_Phone"):
        own.get(_Phone)
    assert own.find(_Phone) is None
    assert OwnParts().find(_Memory) is None


def test_two_parts_of_one_type_are_refused() -> None:
    with pytest.raises(ValueError, match="_Memory"):
        OwnParts((_Memory("one"), _Memory("two")))
