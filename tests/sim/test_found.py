"""The saved stretch and plan, read back exactly and read strictly."""

import json
import re
from pathlib import Path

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


def _changed(change: str) -> str:
    stretch = draw_stretch(2)
    data = json.loads(found_json(stretch, draw_plan(2, stretch, _POINTS)))
    message = data["stretch"]["messages"][0]
    if change == "renamed":
        message["when_s"] = message.pop("at_s")
    elif change == "true for a number":
        data["stretch"]["days"] = True
    elif change == "unknown kind":
        message["kind"] = "shout"
    elif change == "text for a list":
        data["stretch"]["jobs"] = "none"
    else:
        fault = {"kind": "flood", "at": 1.0, "side": None, "target": None, "size": None}
        data["plan"]["faults"] = [fault]
    return json.dumps(data)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("renamed", "where ['at_s', 'kind', 'place', 'text'] belong"),
        ("true for a number", "not a whole number: True"),
        ("unknown kind", "'shout' is none of"),
        ("text for a list", "not a list: 'none'"),
        ("unknown fault", "flood"),
    ],
)
def test_a_file_the_code_has_moved_on_from_fails_with_the_reason(
    change: str, reason: str
) -> None:
    with pytest.raises(ValueError, match=re.escape(reason)):
        read_found(_changed(change))
