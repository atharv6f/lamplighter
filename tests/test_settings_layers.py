"""Tests that your settings, laid over ours, are the ones you wanted."""

import random
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import same_toml, toml_text
from lamplighter.app.settings_layers import changes_from, laid_over

OURS = Path(__file__).resolve().parent.parent / "lamplighter.toml"

type Doc = dict[str, Any]

RULES: Doc = {
    "policy": {
        "approval_minutes": 30,
        "rules": [
            {"id": "reads", "decision": "allow"},
            {"id": "file_changes", "decision": "allow"},
        ],
    }
}


def rules(*given: Doc) -> Doc:
    return {"policy": {**RULES["policy"], "rules": list(given)}}


def ids(doc: Doc) -> list[str]:
    return [rule["id"] for rule in doc["policy"]["rules"]]


def test_nothing_changed_is_nothing_written() -> None:
    assert changes_from(RULES, RULES) == {}
    assert laid_over(RULES, {}) == RULES


def test_only_the_changed_value_is_kept() -> None:
    wanted = {"policy": {**RULES["policy"], "approval_minutes": 90}}
    assert changes_from(RULES, wanted) == {"policy": {"approval_minutes": 90}}


def test_a_rule_you_took_out_stays_out_when_ours_change() -> None:
    reads, writes = RULES["policy"]["rules"]
    yours = changes_from(RULES, rules(reads))
    assert yours == {"removed": [["policy", "rules", "file_changes"]]}
    newer = rules(reads, writes, {"id": "commands", "decision": "ask"})
    assert ids(laid_over(newer, yours)) == ["reads", "commands"]


def test_your_entry_takes_the_place_of_ours_and_a_new_one_comes_last() -> None:
    reads, writes = RULES["policy"]["rules"]
    stricter, own = {**reads, "decision": "ask"}, {"id": "mine", "decision": "deny"}
    yours = changes_from(RULES, rules(stricter, writes, own))
    assert yours == {"policy": {"rules": [stricter, own]}}
    newer = rules(reads, writes, {"id": "commands", "decision": "ask"})
    after = laid_over(newer, yours)
    assert ids(after) == ["reads", "file_changes", "commands", "mine"]
    assert after["policy"]["rules"][0] == stricter


def test_an_order_of_your_own_is_kept() -> None:
    reads, writes = RULES["policy"]["rules"]
    wanted = rules(writes, reads)
    yours = changes_from(RULES, wanted)
    assert yours["whole"] == [["policy", "rules"]]
    assert laid_over(RULES, yours) == wanted


def test_a_limit_you_took_out_stays_out() -> None:
    ours: Doc = {"service": {"daily_runs": 100, "port": 1}}
    yours = changes_from(ours, {"service": {"port": 1}})
    assert laid_over({"service": {"daily_runs": 50, "port": 2}}, yours) == {
        "service": {"port": 2}
    }


@pytest.mark.parametrize("given", ["policy", ["policy"], [[]], [["policy", 3]]])
def test_a_removal_that_names_no_setting_is_refused(given: object) -> None:
    # Passed over in silence, a rule you took out would be back.
    with pytest.raises(ValueError, match="removed must be a list of lists"):
        laid_over(RULES, {"removed": given})


def _plain(rng: random.Random) -> Any:
    return rng.choice([1, 1.0, True, "a", "", ["x", "y"], [], ["x"], 'q"\\\n'])


def _named_list(rng: random.Random) -> list[Doc]:
    names = rng.sample(["a", "b", "c.d", "e f"], rng.randint(0, 4))
    key = rng.choice(["name", "id"])
    return [{key: name, "value": _plain(rng)} for name in names]


def _doc(rng: random.Random, depth: int = 0) -> Doc:
    keys = rng.sample(["k1", "k2", "k.3", "k4"], rng.randint(0, 4))
    return {key: _value(rng, depth) for key in keys}


def _value(rng: random.Random, depth: int) -> Any:
    kind = rng.choice(["plain", "list", "table"])
    if kind == "list":
        return _named_list(rng)
    return _doc(rng, depth + 1) if kind == "table" and depth < 2 else _plain(rng)


def test_what_you_want_comes_back_whatever_it_is() -> None:
    rng = random.Random(7)
    for _ in range(3_000):
        ours, wanted = _doc(rng), _doc(rng)
        # Through the file's own text, which is how it is really kept.
        yours = tomllib.loads(toml_text(changes_from(ours, wanted)))
        assert same_toml(laid_over(ours, yours), wanted), (ours, wanted, yours)


def test_the_real_settings_come_back_from_their_text() -> None:
    ours = tomllib.loads(OURS.read_text(encoding="utf-8"))
    assert same_toml(tomllib.loads(toml_text(ours)), ours)
