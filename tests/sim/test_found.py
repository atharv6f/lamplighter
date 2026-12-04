"""The saved stretch and plan, read back exactly and read strictly."""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.faults.plan import draw_plan
from tests.sim.found import found_json, read_found, save_found
from tests.sim.stretch import draw_stretch

# Made-up names for the calm run's writes, which the plan's kills name.
_POINTS = [f"store.write_{n}" for n in range(60)]


def test_a_stretch_and_its_plan_read_back_the_same() -> None:
    # Several seeds, so jobs, terminal chats and every kind of fault appear.
    for seed in range(12):
        stretch = draw_stretch(seed)
        plan = draw_plan(seed, stretch, _POINTS)
        assert read_found(found_json(stretch, plan)) == (stretch, plan)


def test_a_saved_file_is_named_after_its_seed_and_rule(tmp_path: Path) -> None:
    stretch = draw_stretch(3)
    plan = draw_plan(3, stretch, _POINTS)
    path = save_found(tmp_path / "new", stretch, plan, "jobs_once")
    assert path == tmp_path / "new" / "3-jobs_once.json"
    assert read_found(path.read_text()) == (stretch, plan)


def _renamed(data: dict[str, Any]) -> None:
    message = data["stretch"]["messages"][0]
    message["when_s"] = message.pop("at_s")


def _true_for_a_number(data: dict[str, Any]) -> None:
    data["stretch"]["days"] = True


def _unknown_kind(data: dict[str, Any]) -> None:
    data["stretch"]["messages"][0]["kind"] = "shout"


def _text_for_a_list(data: dict[str, Any]) -> None:
    data["stretch"]["jobs"] = "none"


def _unknown_fault(data: dict[str, Any]) -> None:
    fault = {"kind": "flood", "at": 1.0, "side": None, "target": None, "size": None}
    data["plan"]["faults"] = [fault]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_renamed, "where ['at_s', 'kind', 'place', 'text'] belong"),
        (_true_for_a_number, "not a whole number: True"),
        (_unknown_kind, "'shout' is none of"),
        (_text_for_a_list, "not a list: 'none'"),
        (_unknown_fault, "flood"),
    ],
)
def test_a_file_the_code_has_moved_on_from_fails_with_the_reason(
    change: Callable[[dict[str, Any]], None], reason: str
) -> None:
    stretch = draw_stretch(2)
    data = json.loads(found_json(stretch, draw_plan(2, stretch, _POINTS)))
    change(data)
    with pytest.raises(ValueError, match=re.escape(reason)):
        read_found(json.dumps(data))
