"""How much a yes each act that puts your draft in use takes.

The handler gives every difference between the version in use and the
draft as it would be after the act; the row classes each.
"""

import pytest

from lamplighter.core.link import LEVELS, Difference, level_of
from lamplighter.core.link.levels_draft import (
    AS_LISTED,
    DRAFT_ACTS,
    DRAFT_LEVELS,
    DRAFT_ROW,
    HELD_CHANGES,
    INSTRUCTIONS,
    MODELS,
    NOT_FETCHED,
    ON_THIS_MAC,
    POLICY,
    ROUTES,
    RUN,
    SKILL,
    TOOL_DESCRIPTION,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import CALLS

CLEAN: JsonObject = {HELD_CHANGES: False, ON_THIS_MAC: ["local"]}
HAND_EDITED: JsonObject = {HELD_CHANGES: True, ON_THIS_MAC: ["local"]}

DENY_PUSH: JsonObject = {"id": "no_push", "decision": "deny", "tool": "shell"}
ALLOW_FETCH: JsonObject = {"id": "fetch_ok", "decision": "allow", "tool": "web_fetch"}
ASK_MAIL: JsonObject = {"id": "mail_asks", "decision": "ask", "tool": "send_mail"}
NO_RULES: JsonObject = {"approval_minutes": 30, "rules": []}


def rules(*listed: JsonObject) -> JsonObject:
    return {"approval_minutes": 30, "rules": list(listed)}


def routes(*ladder: str) -> list[JsonValue]:
    return [
        {"id": "private", "when": "private", "models": ["local"]},
        {"id": "default", "when": "always", "models": list(ladder)},
    ]


RUN_TABLE: JsonObject = {
    "max_steps": 40,
    "max_seconds": 900,
    "max_tokens": 400_000,
    "max_micro_dollars": 2_000_000,
    "model_retries": 3,
    "system": "Made-up system text.",
}


def level(field: str, before: JsonValue, after: JsonValue, facts: JsonObject) -> str:
    return level_of(DRAFT_ROW, (Difference(field, before, after),), facts).level


def test_the_acts_whose_level_the_service_decides_share_the_row() -> None:
    assert set(DRAFT_ACTS) == {
        name for name, row in CALLS.items() if row.name in DRAFT_LEVELS
    }
    for act in DRAFT_ACTS:
        assert CALLS[act].confirm == "service", act
        assert LEVELS[act] is DRAFT_ROW, act


def test_putting_the_draft_in_use_is_a_press_unless_it_lets_more_through() -> None:
    # Its handler says nothing of what the draft held, so nothing goes in unread.
    facts: JsonObject = {}
    assert level(SKILL, None, "A new skill.", facts) == "press"
    assert level(POLICY, NO_RULES, rules(DENY_PUSH), facts) == "press"
    assert level(POLICY, NO_RULES, rules(ALLOW_FETCH), facts) == "strong"


# permission.set: "Letting through what asked or was refused adds standing power
# and takes the stronger confirmation. Asking or refusing takes power away and is
# done at once."


def test_a_rule_that_allows_is_strong() -> None:
    assert level(POLICY, NO_RULES, rules(ALLOW_FETCH), CLEAN) == "strong"


def test_a_rule_that_asks_or_denies_is_done_at_once_in_a_clean_draft() -> None:
    assert level(POLICY, NO_RULES, rules(DENY_PUSH), CLEAN) == "none"
    assert level(POLICY, NO_RULES, rules(ASK_MAIL), CLEAN) == "none"


def test_a_rule_that_asks_above_one_that_denies_is_strong() -> None:
    assert (
        level(POLICY, rules(DENY_PUSH), rules(ASK_MAIL, DENY_PUSH), CLEAN) == "strong"
    )


# rule.remove: "Removing a rule that allows takes power away. Removing one
# that asks or denies may add it."


def test_removing_a_rule_that_allows_is_done_and_one_that_denies_is_strong() -> None:
    assert level(POLICY, rules(ALLOW_FETCH), NO_RULES, CLEAN) == "none"
    assert level(POLICY, rules(DENY_PUSH), NO_RULES, CLEAN) == "strong"


# instructions.save: "A press: they are the owner's own words and enforce
# nothing." skill.save, skill.go_back, skill.remove: "A press, as the owner
# confirmed for their own skill."


@pytest.mark.parametrize("field", [INSTRUCTIONS, SKILL, TOOL_DESCRIPTION])
def test_your_own_words_are_done_at_once_in_a_clean_draft(field: str) -> None:
    assert level(field, "Old words.", "New words.", CLEAN) == "none"
    assert level(field, None, "A new skill.", CLEAN) == "none"
    assert level(field, "A skill.", None, CLEAN) == "none"


# model.choose: "A choice that sends more work to the paid model is a press
# on a challenge. A choice that keeps more on this Mac is done at once."


@pytest.mark.parametrize(
    ("before", "after", "found"),
    [
        (("local",), ("local", "frontier"), "press"),
        (("local", "frontier"), ("frontier",), "press"),
        (("local",), ("frontier",), "press"),
        (("frontier",), ("local", "frontier"), "none"),
        (("local", "frontier"), ("local",), "none"),
    ],
)
def test_routes_toward_the_paid_model_are_a_press(
    before: tuple[str, ...], after: tuple[str, ...], found: str
) -> None:
    assert level(ROUTES, routes(*before), routes(*after), CLEAN) == found


# model.assign: "A main or backup model that sends work off this Mac which
# stayed on it is a press on a challenge. Any other change is done at once."


def test_a_backup_on_this_mac_for_a_paid_model_is_done_at_once() -> None:
    assert (
        level(ROUTES, routes("frontier"), routes("frontier", "local"), CLEAN) == "none"
    )


def test_the_first_model_on_a_new_mac_is_done_at_once() -> None:
    # The settings start with a model nobody downloaded, so it did no work.
    new_mac: JsonObject = {**CLEAN, NOT_FETCHED: ["local"]}
    assert level(ROUTES, routes("local"), routes("frontier"), new_mac) == "none"
    assert (
        level(ROUTES, routes("local", "here"), routes("frontier"), new_mac) == "press"
    )
    off_this_mac = [
        {"id": "private", "when": "private", "models": ["frontier"]},
        *routes("frontier")[1:],
    ]
    assert level(ROUTES, routes("local"), off_this_mac, new_mac) == "press"


@pytest.mark.parametrize("shared", [[], [["local"], ["local"]], [[]]])
def test_routes_that_are_not_one_ladder_are_a_press(shared: list[JsonValue]) -> None:
    odd: list[JsonValue] = [
        routes("local")[0],
        *({"id": "x", "when": "always", "models": each} for each in shared),
    ]
    assert level(ROUTES, routes("local"), odd, CLEAN) == "press"
    assert level(ROUTES, odd, routes("local"), CLEAN) == "press"


def test_a_private_route_that_stays_on_this_mac_is_done() -> None:
    old = routes("frontier")
    new = [{"id": "private", "when": "private", "models": ["other"]}, old[1]]
    facts: JsonObject = {**CLEAN, ON_THIS_MAC: ["local", "other"]}
    assert level(ROUTES, old, new, facts) == "none"
    # Taken away or added, it is another table than the one you know.
    assert level(ROUTES, old, new[1:], facts) == "press"
    assert level(ROUTES, old[1:], new, facts) == "press"


def test_a_private_route_with_a_model_not_on_this_mac_is_a_press() -> None:
    old = routes("frontier")
    new = [
        {"id": "private", "when": "private", "models": ["local", "local-small"]},
        old[1],
    ]
    assert level(ROUTES, old, new, CLEAN) == "press"


def test_routes_without_knowing_which_models_are_on_this_mac_are_a_press() -> None:
    facts: JsonObject = {HELD_CHANGES: False}
    assert level(ROUTES, routes("frontier"), routes("local"), facts) == "press"


# A hand edit of the run table that the draft holds: a raised limit lets a
# run spend or do more.


def test_a_trial_limit_moved_either_way_is_done() -> None:
    lower = {**RUN_TABLE, "max_steps": 20}
    higher = {**RUN_TABLE, "max_micro_dollars": 9_000_000}
    assert level(RUN, RUN_TABLE, lower, CLEAN) == "none"
    assert level(RUN, RUN_TABLE, higher, CLEAN) == "none"


def test_any_other_key_of_the_run_table_that_moves_is_strong() -> None:
    other = {**RUN_TABLE, "system": "Other made-up system text."}
    assert level(RUN, RUN_TABLE, other, CLEAN) == "strong"
    # Even a number that goes down: only the four limits of a trial have a rule.
    fewer_retries = {**RUN_TABLE, "model_retries": 1}
    assert level(RUN, RUN_TABLE, fewer_retries, CLEAN) == "strong"


# The draft trap: "If the draft holds other changes that are not in use
# yet, the service answers with a challenge that lists them all."


@pytest.mark.parametrize(
    ("field", "before", "after"),
    [
        (POLICY, NO_RULES, rules(DENY_PUSH)),
        (INSTRUCTIONS, "Old words.", "New words."),
        (SKILL, None, "A new skill."),
        (TOOL_DESCRIPTION, "Old words.", "New words."),
        (ROUTES, routes("frontier"), routes("local")),
        (RUN, RUN_TABLE, {**RUN_TABLE, "max_steps": 20}),
    ],
)
def test_with_other_changes_in_the_draft_a_press_part_asks_for_a_press(
    field: str, before: JsonValue, after: JsonValue
) -> None:
    assert level(field, before, after, CLEAN) == "none"
    assert level(field, before, after, HAND_EDITED) == "press"


def test_without_a_word_on_the_draft_a_press_part_asks_for_a_press() -> None:
    facts: JsonObject = {ON_THIS_MAC: ["local"]}
    assert level(INSTRUCTIONS, "Old words.", "New words.", facts) == "press"


def test_a_hand_edit_that_allows_makes_removing_a_skill_strong() -> None:
    # The skill's own part is a press, but the rule table edited by hand
    # goes in use with it.
    differences = (
        Difference(SKILL, "A skill.", None),
        Difference(POLICY, NO_RULES, rules(ALLOW_FETCH)),
    )
    for act in ("skill.remove", "skill.save", "instructions.save", "model.choose"):
        assert level_of(LEVELS[act], differences, HAND_EDITED).level == "strong"


def test_a_part_with_no_rule_is_strong() -> None:
    assert level("settings/tools", {}, {"shell_max_seconds": 9}, CLEAN) == "strong"


# The models: only one on this Mac may come in, or change, without a
# press.

PAID: JsonObject = {"name": "frontier", "model": "made-up"}
HERE: JsonObject = {"name": "local", "model": "made-up"}


@pytest.mark.parametrize(
    ("before", "after"),
    [([PAID], [PAID, HERE]), ([PAID, HERE], [PAID, {**HERE, "window": 9}])],
)
def test_a_model_on_this_mac_is_added_or_changed_at_once(
    before: list[JsonValue], after: list[JsonValue]
) -> None:
    assert level(MODELS, before, after, CLEAN) == "none"
    assert level(MODELS, before, after, HAND_EDITED) == "press"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ([HERE], [HERE, PAID]),
        ([PAID], [{**PAID, "model": "other"}]),
        ([PAID, HERE], [HERE]),
        ([{**HERE, "weights_sha256": "0"}], [{**HERE, "weights_sha256": "1"}]),
        ([{**HERE, "weights_sha256": "0"}], [HERE]),
        (None, [HERE]),
        ([HERE], "unreadable"),
    ],
)
def test_any_other_change_of_the_models_is_a_press(
    before: JsonValue, after: JsonValue
) -> None:
    assert level(MODELS, before, after, CLEAN) == "press"


def test_a_paid_model_as_the_list_has_it_is_added_at_once_and_not_changed() -> None:
    facts: JsonObject = {**CLEAN, AS_LISTED: ["frontier"]}
    assert level(MODELS, [HERE], [HERE, PAID], facts) == "none"
    assert level(MODELS, [HERE], [HERE, PAID], {**facts, HELD_CHANGES: True}) == "press"
    assert level(MODELS, [{**PAID, "model": "other"}], [PAID], facts) == "press"
    other: JsonObject = {**PAID, "name": "other"}
    assert level(MODELS, [HERE], [HERE, PAID, other], facts) == "press"


def test_models_whose_place_is_not_known_are_a_press() -> None:
    assert level(MODELS, [], [HERE], {HELD_CHANGES: False}) == "press"
