"""Each skill's texts over time, from the configs that were put in use."""

import dataclasses

from lamplighter.app.skill_header import turned_off
from lamplighter.app.skill_history import (
    PutInUse,
    SkillText,
    puts_in_use,
    skill_history,
    skill_rev,
)
from lamplighter.ports import CandidateBody, RolloutRow, rollout_state
from tests.rollout_kit import (
    BY_HAND,
    candidate,
    override,
    promoted,
    reverted,
    shadow,
    withdrawn,
)

FIRST = "---\nname: tidy\ndescription: Keep it tidy.\n---\nFirst words.\n"
SECOND = "---\nname: tidy\ndescription: Keep it tidy.\n---\nSecond words.\n"
OFFERED = candidate("config-c", "config-b", target="tidy").body


def at(minute: int) -> str:
    return f"2026-12-17T10:{minute:02d}:00.000Z"


def put(minute: int, config: str, made: CandidateBody | None = None) -> PutInUse:
    return PutInUse(at(minute), config, made, unmeasured=False)


def test_a_text_that_changed_is_kept_as_an_earlier_one() -> None:
    found = skill_history(
        [(put(1, "a"), {"tidy": FIRST}), (put(2, "b"), {"tidy": SECOND})]
    )
    held = found["tidy"]
    assert held.current is not None
    assert (held.current.rev, held.current.since) == (skill_rev(SECOND), at(2))
    assert [(text.rev, text.since) for text in held.earlier] == [
        (skill_rev(FIRST), at(1))
    ]


def test_a_text_kept_by_a_later_config_keeps_its_first_time() -> None:
    found = skill_history(
        [(put(1, "a"), {"tidy": FIRST}), (put(2, "b"), {"tidy": FIRST, "x": SECOND})]
    )
    held = found["tidy"]
    assert held.current is not None and held.current.since == at(1)
    assert held.earlier == ()


def test_a_skill_out_of_use_keeps_its_texts() -> None:
    found = skill_history(
        [
            (put(1, "a"), {"tidy": FIRST}),
            (put(2, "b"), {"tidy": SECOND}),
            (put(3, "c"), {}),
        ]
    )
    held = found["tidy"]
    assert held.current is None
    assert [text.rev for text in held.earlier] == [skill_rev(SECOND), skill_rev(FIRST)]


def test_a_text_back_in_use_is_not_an_earlier_one_and_is_listed_once() -> None:
    found = skill_history(
        [
            (put(1, "a"), {"tidy": FIRST}),
            (put(2, "b"), {"tidy": SECOND}),
            (put(3, "c"), {"tidy": FIRST}),
            (put(4, "d"), {"tidy": SECOND}),
        ]
    )
    held = found["tidy"]
    assert held.current is not None and held.current.since == at(4)
    assert [(text.rev, text.since) for text in held.earlier] == [
        (skill_rev(FIRST), at(3))
    ]


def test_earlier_texts_are_in_the_order_each_last_left_use() -> None:
    third = SECOND.replace("Second", "Third")
    found = skill_history(
        [
            (put(1, "a"), {"tidy": FIRST}),
            (put(2, "b"), {"tidy": SECOND}),
            (put(3, "c"), {"tidy": FIRST}),
            (put(4, "d"), {"tidy": third}),
        ]
    )
    assert [text.rev for text in found["tidy"].earlier] == [
        skill_rev(FIRST),
        skill_rev(SECOND),
    ]


def test_a_text_a_model_wrote_is_lamplighters_and_stays_so_when_it_comes_back() -> None:
    offered = dataclasses.replace(OFFERED, from_outside=True)
    found = skill_history(
        [
            (put(1, "a"), {"tidy": FIRST}),
            (put(2, "c", offered), {"tidy": SECOND}),
            (put(3, "a"), {"tidy": FIRST}),
            (put(4, "c"), {"tidy": SECOND}),
        ]
    )
    held = found["tidy"]
    assert held.current is not None
    assert (held.current.author, held.current.from_outside) == ("lamplighter", True)
    assert [text.author for text in held.earlier] == ["you"]


def test_a_candidate_of_another_skill_or_yours_leaves_the_text_yours() -> None:
    other = dataclasses.replace(OFFERED, target="other")
    yours = dataclasses.replace(OFFERED, proposer=BY_HAND)
    for made in (other, yours):
        found = skill_history([(put(1, "c", made), {"tidy": FIRST})])
        current = found["tidy"].current
        assert isinstance(current, SkillText) and current.author == "you"


def test_a_text_put_in_use_with_no_trial_is_marked() -> None:
    untried = PutInUse(at(1), "c", OFFERED, unmeasured=True)
    current = skill_history([(untried, {"tidy": FIRST})])["tidy"].current
    assert current is not None and current.unmeasured


def test_the_rows_that_make_a_config_active_are_the_ones_the_state_counts() -> None:
    made = candidate("config-c", "config-a", target="tidy")
    rows: list[RolloutRow] = [
        override("config-a", None),
        made,
        shadow("config-c"),
        promoted("config-c", "report-1"),
        candidate("config-d", "config-c"),
        withdrawn("config-d"),
        reverted("config-a", "config-c"),
        override("config-c", "config-a", candidate="config-c"),
    ]
    puts = puts_in_use(rows)
    assert [each.config for each in puts] == [
        "config-a",
        "config-c",
        "config-a",
        "config-c",
    ]
    assert puts[-1].config == rollout_state(rows).active
    assert [each.candidate for each in puts] == [None, made.body, None, made.body]


def test_the_switch_of_a_skill_makes_no_earlier_text() -> None:
    found = skill_history(
        [
            (put(1, "a"), {"tidy": FIRST}),
            (put(2, "b"), {"tidy": turned_off(FIRST)}),
        ]
    )
    held = found["tidy"]
    assert held.current is not None
    assert (held.current.rev, held.current.text) == (skill_rev(FIRST), FIRST)
    assert (held.current.on, held.current.since) == (False, at(1))
    assert held.earlier == ()
