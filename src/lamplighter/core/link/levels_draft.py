"""The level row of the acts that put your whole draft in use.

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
- A model added to the settings is done at once when it runs on this Mac,
  and when it is exactly as the product's own list has it, or an account
  you added: that a run may then leave this Mac is a change of the routes,
  classed there. Any other change of the models is strong.
- Any other part has no rule here and is strong.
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
MODELS = "settings/models"
RUN = "settings/run"
INSTRUCTIONS = "instructions"
SKILL = "skill"
TOOL_DESCRIPTION = "tool_description"

# The facts a handler gives the row. `held_changes` says the draft differed
# from the version in use before the act. `on_this_mac` names the models
# that run on this Mac in each version that has them, and `as_listed` those
# that are in the new version just as the list of providers' models has them,
# or an account you added.
# `not_fetched` names the models whose weights are not on this Mac.
HELD_CHANGES = "held_changes"
ON_THIS_MAC = "on_this_mac"
AS_LISTED = "as_listed"
NOT_FETCHED = "not_fetched"

# The limits of one run. Any other key of the run table that changes is a
# change this row cannot class.
_RUN_LIMITS = ("max_steps", "max_seconds", "max_tokens", "max_micro_dollars")
_PRIVATE = "private"
# The field that holds a model to certain weights.
_WEIGHTS = "weights_sha256"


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


def models_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the models: strong unless it only adds some that are known."""
    if adds_only_known(difference.before, difference.after, facts):
        return _at_least_a_press("none", facts)
    return "strong"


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

    Each is a list of routes as a stored config holds them. A private route
    that is added, taken away or given a model that is not on this Mac,
    routes that are not one ladder for all other work, and models whose
    place is not known, all count as sending more. Routes whose models were
    never downloaded kept no work here, so the first model you pick on a new
    Mac sends no more than before.
    """
    here = facts.get(ON_THIS_MAC)
    if not isinstance(here, list):
        return True
    on_this_mac = frozenset(name for name in here if isinstance(name, str))
    old, new = _tables(before), _tables(after)
    if old is None or new is None:
        return True
    if not _private_stays(_private(old), _private(new), on_this_mac):
        return True
    old_shared, new_shared = _ladders(_shared(old)), _ladders(_shared(new))
    if len(old_shared) != 1 or len(new_shared) != 1:
        return old != new
    if _none_answers(old_shared[0], facts):
        return False
    return sends_more_off_this_mac(old_shared[0], new_shared[0], on_this_mac)


def _none_answers(ladder: list[str], facts: JsonObject) -> bool:
    absent = facts.get(NOT_FETCHED)
    return isinstance(absent, list) and all(name in absent for name in ladder)


def adds_only_known(before: JsonValue, after: JsonValue, facts: JsonObject) -> bool:
    """Say whether the models `after` are those of `before` and new ones that are known.

    One is known when it runs on this Mac, or is as the product's list has it.
    A model on a server you run yourself may change too: its entry says how
    it is asked, and holds nobody to certain weights.
    """
    here = facts.get(ON_THIS_MAC)
    old, new = _by_name(before), _by_name(after)
    if not isinstance(here, list) or old is None or new is None:
        return False
    if not old.keys() <= new.keys():
        return False
    listed = facts.get(AS_LISTED)
    known = [*here, *(listed if isinstance(listed, list) else ())]
    changed = [name for name, table in new.items() if old.get(name) != table]
    pinned = [name for name in changed if _WEIGHTS in old.get(name, {})]
    added = [name for name in changed if name not in old]
    moved = [name for name in changed if name in old]
    return (
        not pinned
        and all(name in known for name in added)
        and all(name in here for name in moved)
    )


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


def _tables(value: JsonValue) -> list[Mapping[str, JsonValue]] | None:
    if not isinstance(value, list) or not all(isinstance(each, dict) for each in value):
        return None
    return cast(list[Mapping[str, JsonValue]], value)


def _private(routes: list[Mapping[str, JsonValue]]) -> list[Mapping[str, JsonValue]]:
    return [route for route in routes if route.get("when") == _PRIVATE]


def _shared(routes: list[Mapping[str, JsonValue]]) -> list[Mapping[str, JsonValue]]:
    # The routes every run that is not private may take.
    return [route for route in routes if route.get("when") != _PRIVATE]


def _private_stays(
    old: list[Mapping[str, JsonValue]],
    new: list[Mapping[str, JsonValue]],
    on_this_mac: frozenset[str],
) -> bool:
    if old == new:
        return True
    named = {name for ladder in _ladders(new) for name in ladder}
    return len(old) == len(new) and named <= on_this_mac


def _by_name(models: JsonValue) -> dict[str, Mapping[str, JsonValue]] | None:
    tables = _tables(models)
    return None if tables is None else {str(t.get("name")): t for t in tables}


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
    MODELS: models_level,
    RUN: run_level,
    INSTRUCTIONS: own_words_level,
    SKILL: own_words_level,
    TOOL_DESCRIPTION: own_words_level,
}

# The acts whose level the service decides and that put the draft in use.
# `config.use_draft` is one more: the contract makes it strong whatever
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
    "model.assign_from_app",
    "model.assign_from_provider",
)

DRAFT_LEVELS: Mapping[str, LevelRow] = dict.fromkeys(DRAFT_ACTS, DRAFT_ROW)
