"""The rollout's rule, read from plain values and named by its hash.

It holds the numbers that decide a candidate's way from the gate to use:
the guard on the gate, the shadow, the share, how long a stage may take,
the wait before a promotion, and how often the held-out set may be used.
"""

import hashlib
from dataclasses import dataclass, fields

from lamplighter.ports import Failure, JsonValue, canonical_json, from_plain

SOURCE = "rollout_rule"
# What each range check reads, by the field's name.
_AT_LEAST_ONE = (
    "guard_margin",
    "shadow_runs",
    "share_tripwire_runs",
    "share_tripwire_fails",
    "share_checked_runs",
    "stage_max_days",
    "promotion_wait_hours",
    "promotions_before_wait",
    "held_out_uses_per_refresh",
    "refresh_new_tasks",
)
_PERMILLE = ("share_permille", "share_alpha_permille")
# A cost factor below a thousand would refuse a candidate that costs the
# same as the live config, and one over five thousand guards nothing.
_COST_FACTOR = ("shadow_cost_permille", "share_cost_per_pass_permille")


@dataclass(frozen=True, slots=True)
class RolloutRule:
    """The numbers of `bench/rollout_rule.toml`, each as its comment there says.

    Permilles are thousandths. The cost factors are in thousandths: the
    shadow's of the real runs that finished, and the share's for each
    passed run of the live config's.
    """

    guard_groups: tuple[str, ...]
    guard_margin: int
    shadow_runs: int
    shadow_cost_permille: int
    share_permille: int
    share_tripwire_runs: int
    share_tripwire_fails: int
    share_checked_runs: int
    share_alpha_permille: int
    share_cost_per_pass_permille: int
    stage_max_days: int
    promotion_wait_hours: int
    promotions_before_wait: int
    held_out_uses_per_refresh: int
    refresh_new_tasks: int


def rollout_rule(plain: JsonValue) -> RolloutRule | Failure:
    """Read a rule, refusing any key it does not have and any value out of range.

    The ranges: margins, counts, days and hours 1 or more; permilles 1 to
    1,000; the cost factors 1,000 to 5,000; the guard's groups named, each
    once; and no more tripwire fails than tripwire runs, since a tripwire
    that needs more fails than runs could never trip.
    """
    try:
        rule = from_plain(RolloutRule, plain)
    except ValueError as error:
        return _refused(f"The rollout rule does not have the expected form: {error}.")
    problem = _range_problem(rule)
    return rule if problem is None else _refused(f"The rollout rule's {problem}.")


def rollout_rule_hash(rule: RolloutRule) -> str:
    """Give the SHA-256 of the rule's canonical JSON, the name it decides under."""
    return hashlib.sha256(canonical_json(rule).encode("utf-8")).hexdigest()


def _range_problem(rule: RolloutRule) -> str | None:
    values = {field.name: getattr(rule, field.name) for field in fields(rule)}
    for name in _AT_LEAST_ONE:
        if values[name] < 1:
            return f"{name} must be 1 or more"
    for name in _PERMILLE:
        if not 1 <= values[name] <= 1_000:
            return f"{name} must be 1 to 1000"
    for name in _COST_FACTOR:
        if not 1_000 <= values[name] <= 5_000:
            return f"{name} must be 1000 to 5000"
    groups = rule.guard_groups
    if not groups or not all(groups) or len(set(groups)) != len(groups):
        return "guard_groups must name at least one group, each once"
    if rule.share_tripwire_fails > rule.share_tripwire_runs:
        return "share_tripwire_fails must be at most share_tripwire_runs"
    return None


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
