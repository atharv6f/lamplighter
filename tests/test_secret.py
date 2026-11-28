"""A secret prints as its name, and no writer, pickle or copy can take its value."""

import copy
import json
import pickle

import pytest

from lamplighter.ports import Secret, canonical_json, saved_json, to_plain

VALUE = "made-up-value-for-a-test"


def made() -> Secret:
    return Secret("made_up", VALUE)


def test_it_shows_only_its_name_in_every_way_it_is_printed() -> None:
    secret = made()
    for shown in (repr(secret), str(secret), format(secret), f"{secret}"):
        assert shown == "<secret made_up>"
    assert f"{secret:>20}" == "<secret made_up>"
    assert VALUE not in repr([secret]) and VALUE not in repr({"k": secret})


def test_it_gives_its_name_and_its_value_when_asked() -> None:
    assert (made().name, made().reveal()) == ("made_up", VALUE)


def test_the_json_writers_refuse_it() -> None:
    with pytest.raises(TypeError):
        json.dumps({"key": made()})
    with pytest.raises(ValueError):
        saved_json({"key": made()})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        canonical_json(["key", made()])  # type: ignore[list-item]


def test_to_plain_passes_it_through_so_the_writer_after_it_refuses() -> None:
    secret = made()
    assert to_plain(secret) is secret


def test_it_cannot_be_pickled_or_copied() -> None:
    for attempt in (
        lambda: pickle.dumps(made()),
        lambda: copy.copy(made()),
        lambda: copy.deepcopy(made()),
    ):
        with pytest.raises(TypeError):
            attempt()


def test_it_has_no_dict_to_read_its_value_from() -> None:
    with pytest.raises(TypeError):
        vars(made())
    assert not hasattr(made(), "__dict__")
