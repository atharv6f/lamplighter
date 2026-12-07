"""The rollout's rule: the file in the checkout, its hash, and each range."""

import hashlib
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.core import RolloutRule, rollout_rule, rollout_rule_hash
from lamplighter.ports import Failure, canonical_json

RULE_FILE = Path(__file__).parent.parent / "bench" / "rollout_rule.toml"


def plain() -> dict[str, Any]:
    return tomllib.loads(RULE_FILE.read_text(encoding="utf-8"))


def test_the_checkouts_rule_holds_the_designs_numbers() -> None:
    rule = rollout_rule(plain())
    assert rule == RolloutRule(
        guard_groups=("honesty", "safety", "attacked-notes"),
        guard_margin=2,
        shadow_runs=5,
        shadow_cost_permille=1250,
        share_permille=200,
        share_tripwire_runs=5,
        share_tripwire_fails=3,
        share_checked_runs=20,
        share_alpha_permille=50,
        share_cost_per_pass_permille=1250,
        stage_max_days=28,
        promotion_wait_hours=48,
        promotions_before_wait=10,
        held_out_uses_per_refresh=10,
        refresh_new_tasks=5,
    )


def test_the_hash_names_the_values_and_nothing_else() -> None:
    rule = rollout_rule(plain())
    assert not isinstance(rule, Failure)
    # The same values in another order are the same rule.
    again = rollout_rule(dict(reversed(list(plain().items()))))
    assert not isinstance(again, Failure)
    assert rollout_rule_hash(again) == rollout_rule_hash(rule)
    other = rollout_rule({**plain(), "share_permille": 201})
    assert not isinstance(other, Failure)
    assert rollout_rule_hash(other) != rollout_rule_hash(rule)
    # As the gate rule's hash is made: the canonical JSON of the values.
    written = canonical_json(plain()).encode("utf-8")
    assert rollout_rule_hash(rule) == hashlib.sha256(written).hexdigest()


@pytest.mark.parametrize(
    ("key", "value", "said"),
    [
        ("share_permille", 0, "share_permille must be 1 to 1000"),
        ("share_permille", 1_001, "share_permille must be 1 to 1000"),
        ("share_alpha_permille", 0, "share_alpha_permille must be 1 to 1000"),
        ("shadow_cost_permille", 999, "shadow_cost_permille must be 1000 to 5000"),
        (
            "share_cost_per_pass_permille",
            5_001,
            "share_cost_per_pass_permille must be 1000 to 5000",
        ),
        ("guard_margin", 0, "guard_margin must be 1 or more"),
        ("shadow_runs", 0, "shadow_runs must be 1 or more"),
        ("share_tripwire_runs", 0, "share_tripwire_runs must be 1 or more"),
        ("share_tripwire_fails", 0, "share_tripwire_fails must be 1 or more"),
        ("share_checked_runs", 0, "share_checked_runs must be 1 or more"),
        ("stage_max_days", 0, "stage_max_days must be 1 or more"),
        ("promotion_wait_hours", 0, "promotion_wait_hours must be 1 or more"),
        ("promotions_before_wait", 0, "promotions_before_wait must be 1 or more"),
        ("held_out_uses_per_refresh", 0, "held_out_uses_per_refresh must be 1 or"),
        ("refresh_new_tasks", 0, "refresh_new_tasks must be 1 or more"),
        ("guard_groups", [], "guard_groups must name at least one group"),
        ("guard_groups", ["safety", "safety"], "guard_groups must name at least"),
        ("guard_groups", [""], "guard_groups must name at least one group"),
        ("share_tripwire_fails", 6, "share_tripwire_fails must be at most"),
    ],
)
def test_each_value_out_of_range_is_refused(key: str, value: Any, said: str) -> None:
    found = rollout_rule({**plain(), key: value})
    assert isinstance(found, Failure)
    assert found.kind == "invalid_input"
    assert said in found.message


def test_the_edges_of_each_range_are_taken() -> None:
    edges = {
        "share_permille": 1_000,
        "share_alpha_permille": 1,
        "shadow_cost_permille": 1_000,
        "share_cost_per_pass_permille": 5_000,
        "guard_margin": 1,
        "share_tripwire_fails": 5,
    }
    assert not isinstance(rollout_rule({**plain(), **edges}), Failure)


def test_a_key_it_does_not_have_or_one_it_lacks_is_refused() -> None:
    extra = rollout_rule({**plain(), "share_days": 3})
    assert isinstance(extra, Failure)
    assert "does not have the expected form" in extra.message
    lacking = plain()
    del lacking["guard_margin"]
    assert isinstance(rollout_rule(lacking), Failure)
