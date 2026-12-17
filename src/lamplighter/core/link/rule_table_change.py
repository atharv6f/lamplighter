"""Whether a change of your rule table lets anything through that it did not.

The table is read top down and the first rule that matches decides, so a
rule's place matters as much as its decision. The service does not try
to prove that two rules never meet. A change counts as safe only when it
is made of steps that each can only make the table stricter:

- a rule that denies is added anywhere;
- a rule that asks is added with no rule that denies after it, since an
  asking rule above a denying one would turn some refusals into questions;
- a rule keeps its id, its match and its place among the others, and its
  decision moves from allow to ask or deny, or from ask to deny;
- a rule that allows is removed.

Anything else lets something through: a rule that allows is added, a rule
that asks or denies is removed, a rule's match changes, or the rules kept
change their order. So does a table that cannot be read as one.
"""

from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.ports.json_value import JsonValue

# How much each decision lets through, the least first.
_STRICTNESS = {"deny": 0, "ask": 1, "allow": 2}
# What a rule matches on. A rule with the same id and another match is
# another rule.
_MATCH_KEYS = ("tool", "action_class", "command")


def table_loosens(before: JsonValue, after: JsonValue) -> bool:
    """Say whether the policy table `after` may let through what `before` did not.

    Each is a policy table as a stored config holds it: `rules`, a list of
    rules each with an `id` and a `decision`, and `approval_minutes`. How
    long a question stays open is not looked at: a longer wait lets nothing
    through without a yes.
    """
    old_rules, new_rules = _rules(before), _rules(after)
    if old_rules is None or new_rules is None:
        return True
    old = {_id(rule): rule for rule in old_rules}
    new = {_id(rule): rule for rule in new_rules}
    if len(old) != len(old_rules) or len(new) != len(new_rules):
        # Two rules under one id: the table is not one the settings take.
        return True
    return (
        _removes_a_stop(old, new)
        or _moves_a_kept_rule(old_rules, new_rules, new, old)
        or any(_kept_rule_loosens(old[name], new[name]) for name in old if name in new)
        or _adds_an_opening(new_rules, old)
    )


def _rules(table: JsonValue) -> list[Mapping[str, JsonValue]] | None:
    # The table's rules, or None when it is not a table of rules.
    if not isinstance(table, dict):
        return None
    rules = table.get("rules", [])
    if not isinstance(rules, list):
        return None
    found: list[Mapping[str, JsonValue]] = []
    for rule in rules:
        if not isinstance(rule, dict) or rule.get("decision") not in _STRICTNESS:
            return None
        if not isinstance(rule.get("id"), str):
            return None
        found.append(cast(Mapping[str, JsonValue], rule))
    return found


def _id(rule: Mapping[str, JsonValue]) -> str:
    return cast(str, rule["id"])


def _strictness(rule: Mapping[str, JsonValue]) -> int:
    return _STRICTNESS[cast(str, rule["decision"])]


def _removes_a_stop(
    old: Mapping[str, Mapping[str, JsonValue]],
    new: Mapping[str, Mapping[str, JsonValue]],
) -> bool:
    # A removed rule that asked or denied stopped something it no longer stops.
    return any(
        _strictness(rule) < _STRICTNESS["allow"]
        for name, rule in old.items()
        if name not in new
    )


def _moves_a_kept_rule(
    old_rules: Sequence[Mapping[str, JsonValue]],
    new_rules: Sequence[Mapping[str, JsonValue]],
    new: Mapping[str, Mapping[str, JsonValue]],
    old: Mapping[str, Mapping[str, JsonValue]],
) -> bool:
    # The rules both tables hold, in each table's order. A rule moved above
    # another may now decide what the other decided.
    kept_before = [_id(rule) for rule in old_rules if _id(rule) in new]
    kept_after = [_id(rule) for rule in new_rules if _id(rule) in old]
    return kept_before != kept_after


def _kept_rule_loosens(
    before: Mapping[str, JsonValue], after: Mapping[str, JsonValue]
) -> bool:
    if any(before.get(key) != after.get(key) for key in _MATCH_KEYS):
        return True
    return _strictness(after) > _strictness(before)


def _adds_an_opening(
    new_rules: Sequence[Mapping[str, JsonValue]],
    old: Mapping[str, Mapping[str, JsonValue]],
) -> bool:
    # A new rule that allows lets its match through. A new rule that asks
    # turns into a question what a rule below it would have refused.
    for place, rule in enumerate(new_rules):
        if _id(rule) in old:
            continue
        decision = rule["decision"]
        if decision == "allow":
            return True
        below = new_rules[place + 1 :]
        if decision == "ask" and any(other["decision"] == "deny" for other in below):
            return True
    return False
