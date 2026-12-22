"""The level row of the eight acts that put your whole draft in use.

Rules, routes, instructions and skills are parts of the version in use.
An act that changes one of them changes your draft and puts the whole
draft in use, and the draft may hold edits you made by hand that are not
in use yet. So the handler of each gives the differences between the
version in use and the draft as it would be after the act, one for each
part that differs, and this one row classes them all.

- A part that lets more through asks for the stronger confirmation: a
  rule table that may let through what it stopped, routes that send more
  work off this Mac, a limit of a run raised.
- Your own words, which enforce nothing, are done at once: instructions,
  a skill, a tool's description.
- When the draft held other changes before the act, every part asks at
  least for a press, so you still read what goes in use with it.
- Any other part, such as the models table, has no rule here and is
  strong.
"""

from collections.abc import Mapping
from typing import cast

from lamplighter.core.link.confirm_level import Difference, FieldRule, LevelRow
from lamplighter.core.link.route_choice import sends_more_off_this_mac
from lamplighter.core.link.rule_table_change import table_loosens
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import ConfirmLevel

# The name of each part of a version, as a difference names it.
POLICY = "settings/policy"
ROUTES = "settings/routes"
RUN = "settings/run"
INSTRUCTIONS = "instructions"
SKILL = "skill"
TOOL_DESCRIPTION = "tool_description"

# The facts a handler gives the row. `held_changes` says the draft differed
# from the version in use before the act. `on_this_mac` names the models
# that run on this Mac in both versions.
HELD_CHANGES = "held_changes"
ON_THIS_MAC = "on_this_mac"

# The limits of one run. Any other key of the run table that changes is a
# change this row cannot class.
_RUN_LIMITS = ("max_steps", "max_seconds", "max_tokens", "max_micro_dollars")
_PRIVATE = "private"


def _at_least_a_press(level: ConfirmLevel, facts: JsonObject) -> ConfirmLevel:
    # With other changes in the draft, nothing goes in use unread.
    if level == "none" and facts.get(HELD_CHANGES) is not False:
        return "press"
    return level


def policy_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the rule table: strong when it may let more through."""
    if table_loosens(difference.before, difference.after):
        return "strong"
    return _at_least_a_press("none", facts)


def routes_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the routes: strong when it may send more off this Mac."""
    if routes_send_more(difference.before, difference.after, facts):
        return "strong"
    return _at_least_a_press("none", facts)


def run_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the run table: strong if a limit rises or another key moves."""
    if run_limits_raised(difference.before, difference.after):
        return "strong"
    return _at_least_a_press("none", facts)


def own_words_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of your own words: instructions, a skill or a tool's description.

    They tell the model things and enforce nothing, so alone they are done
    at once.
    """
    del difference
    return _at_least_a_press("none", facts)


def routes_send_more(before: JsonValue, after: JsonValue, facts: JsonObject) -> bool:
    """Say whether the routes `after` may send work off this Mac that `before` kept.

    Each is a list of routes as a stored config holds them. A change of a
    private route, routes that are not one ladder for all other work, or
    models whose place is not known, all count as sending more.
    """
    here = facts.get(ON_THIS_MAC)
    if not isinstance(here, list):
        return True
    on_this_mac = frozenset(name for name in here if isinstance(name, str))
    old, new = _routes(before), _routes(after)
    if old is None or new is None:
        return True
    if _private(old) != _private(new):
        return True
    old_shared, new_shared = _ladders(_shared(old)), _ladders(_shared(new))
    if len(old_shared) != 1 or len(new_shared) != 1:
        return old != new
    return sends_more_off_this_mac(old_shared[0], new_shared[0], on_this_mac)


def run_limits_raised(before: JsonValue, after: JsonValue) -> bool:
    """Say whether the run table `after` raises a limit, or moves any other key."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return True
    for key in before.keys() | after.keys():
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if key not in _RUN_LIMITS or not isinstance(old, int):
            return True
        if not isinstance(new, int) or new > old:
            return True
    return False


def _routes(value: JsonValue) -> list[Mapping[str, JsonValue]] | None:
    if not isinstance(value, list) or not all(isinstance(each, dict) for each in value):
        return None
    return cast(list[Mapping[str, JsonValue]], value)


def _private(routes: list[Mapping[str, JsonValue]]) -> list[Mapping[str, JsonValue]]:
    return [route for route in routes if route.get("when") == _PRIVATE]


def _shared(routes: list[Mapping[str, JsonValue]]) -> list[Mapping[str, JsonValue]]:
    # The routes every run that is not private may take.
    return [route for route in routes if route.get("when") != _PRIVATE]


def _ladders(routes: list[Mapping[str, JsonValue]]) -> list[list[str]]:
    ladders: list[list[str]] = []
    for route in routes:
        models = route.get("models")
        names = models if isinstance(models, list) else []
        ladder = [name for name in names if isinstance(name, str)]
        if ladder:
            ladders.append(ladder)
    return ladders


DRAFT_ROW: Mapping[str, FieldRule] = {
    POLICY: policy_level,
    ROUTES: routes_level,
    RUN: run_level,
    INSTRUCTIONS: own_words_level,
    SKILL: own_words_level,
    TOOL_DESCRIPTION: own_words_level,
}

# The acts whose level the service decides and that put the draft in use.
# `config.use_draft` is the ninth: the contract makes it strong whatever
# it holds.
DRAFT_ACTS = (
    "rule.put",
    "rule.remove",
    "instructions.save",
    "skill.save",
    "skill.go_back",
    "skill.remove",
    "model.choose",
    "model.assign",
)

DRAFT_LEVELS: Mapping[str, LevelRow] = dict.fromkeys(DRAFT_ACTS, DRAFT_ROW)
