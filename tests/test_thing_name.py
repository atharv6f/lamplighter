"""Tests of the one name of a saved thing and its link."""

import json
from pathlib import Path
from typing import Any

import pytest

from lamplighter.ports import THING_KINDS, ThingName, read_thing_link, thing_link

# The links the app must read the same way, once it reads any.
_SAMPLES: dict[str, Any] = json.loads(
    (Path(__file__).parent / "thing_link_samples.json").read_text("utf-8")
)


@pytest.mark.parametrize("sample", _SAMPLES["links"], ids=lambda each: each["text"])
def test_a_name_and_its_link_say_the_same(sample: dict[str, Any]) -> None:
    name = ThingName(sample["kind"], sample["id"], sample["part"], sample["at"])
    assert thing_link(name) == sample["text"]
    assert read_thing_link(sample["text"]) == name


@pytest.mark.parametrize("text", _SAMPLES["not_links"])
def test_a_text_no_name_gives_is_no_link(text: str) -> None:
    assert read_thing_link(text) is None


def test_the_samples_have_a_link_of_every_kind() -> None:
    assert {each["kind"] for each in _SAMPLES["links"]} == set(THING_KINDS)


@pytest.mark.parametrize(
    ("thing_id", "part", "at"),
    [("no id", None, None), ("tea", "0", None), ("tea", None, 0), ("tea", None, -1)],
)
def test_a_name_that_breaks_the_rule_cannot_be_made(
    thing_id: str, part: str | None, at: int | None
) -> None:
    with pytest.raises(ValueError, match="chat"):
        ThingName("chat", thing_id, part, at)


def test_a_kind_with_no_parts_or_versions_refuses_one() -> None:
    with pytest.raises(ValueError, match="job"):
        ThingName("job", "morning-bills", part="3")
    with pytest.raises(ValueError, match="job"):
        ThingName("job", "morning-bills", at=3)
