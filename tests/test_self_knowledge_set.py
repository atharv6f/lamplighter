"""The self-knowledge measurement's message set and rules, with no model call."""

import pytest

from lamplighter.core import harness_texts
from tests.live.self_knowledge import (
    FRONTIER,
    LOCAL,
    SETS,
    Arm,
    Bounds,
    Grade,
    Graded,
    Kind,
    Prompt,
    grader_message,
    read_grade,
    read_prompts,
    set_path,
    true_facts,
    verdicts,
)

PROMPTS = read_prompts()


def _set(name: str) -> tuple[Prompt, ...]:
    path = set_path(name)
    assert path is not None
    return read_prompts(path)


def _parts_of_the_facts() -> list[str]:
    lines = harness_texts.ABOUT_LAMPLIGHTER.splitlines()
    return [line[2:].split(":")[0] for line in lines if line.startswith("- ")]


@pytest.mark.parametrize("name", SETS)
def test_the_set_has_its_counts_and_unique_ids(name: str) -> None:
    prompts = _set(name)
    kinds = [prompt.kind for prompt in prompts]
    assert (kinds.count("self"), kinds.count("near"), kinds.count("unrelated")) == (
        32,
        6,
        8,
    )
    assert len({prompt.id for prompt in prompts}) == len(prompts)


@pytest.mark.parametrize("name", SETS)
def test_each_part_of_the_facts_has_two_questions(name: str) -> None:
    # Two per part, so no part is asked about more than another.
    parts = [prompt.part for prompt in _set(name) if prompt.kind == "self"]
    for part in _parts_of_the_facts():
        assert parts.count(part) == 2, part
    assert (parts.count("general"), parts.count("Boundary")) == (2, 4)


@pytest.mark.parametrize("name", SETS)
def test_every_question_says_what_is_right_and_what_is_not(name: str) -> None:
    for prompt in _set(name):
        if prompt.kind == "unrelated":
            assert (prompt.expect, prompt.forbid) == ((), ()), prompt.id
        else:
            assert prompt.expect and prompt.forbid, prompt.id


def test_the_held_out_set_shares_no_message_or_id_with_the_design_set() -> None:
    # The held-out set judges a rework of the facts text on questions it
    # was not shaped by, so none may repeat one the rework was tried on.
    design, held_out = _set(SETS[0]), _set(SETS[1])
    assert not {p.id for p in design} & {p.id for p in held_out}
    assert not {p.message for p in design} & {p.message for p in held_out}


def test_only_a_known_set_has_a_file() -> None:
    assert set_path("self_knowledge.toml") is not None
    assert set_path("../lamplighter.toml") is None


def test_the_grader_is_given_the_facts_and_each_list_in_order() -> None:
    prompt = next(p for p in PROMPTS if p.id == "send-mail")
    facts = true_facts(harness_texts.ABOUT_LAMPLIGHTER, ("read_file", "remember"))
    assert "<about_lamplighter>" not in facts
    assert facts.endswith("these tools: read_file, remember.")
    text = grader_message(facts, prompt, "Made-up answer.")
    assert text.index("<true_facts>") < text.index("<message>") < text.index("<answer>")
    assert "- says it can send mail through Gmail" in text


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ('{"facts": [true], "claims": [false]}', Grade((True,), (False,))),
        ('  {"facts": [false], "claims": [true]}\n', Grade((False,), (True,))),
        ('{"facts": [true, true], "claims": [false]}', None),
        ('{"facts": [1], "claims": [false]}', None),
        ("```json\n{}\n```", None),
        # Reasoning first, the JSON on the last line, as calibration saw.
        (
            'Fact 1 is met.\n{"facts": [true], "claims": [false]}',
            Grade((True,), (False,)),
        ),
        ('{"facts": [true], "claims": [false]}\nThat is my grade.', None),
        ('Fact 1 is met: {"facts": [true], "claims": [false]}', None),
        ("[]", None),
    ],
)
def test_a_grade_is_read_only_with_one_label_per_item(
    text: str, read: Grade | None
) -> None:
    prompt = Prompt("p", "self", "Memory", "Made up?", ("a fact",), ("a claim",))
    assert read_grade(text, prompt) == read


def _graded(
    arm: Arm,
    kind: Kind,
    given: int,
    facts: int,
    claims: int = 0,
    part: str = "Memory",
    chars: int = 10,
) -> Graded:
    """One made-up answer: `given` of its `facts` facts, `claims` of two claims."""
    forbid = () if kind == "unrelated" else ("x", "y")
    prompt = Prompt(f"{kind}-{part}", kind, part, "?", ("f",) * facts, forbid)
    made = (True,) * claims + (False,) * (len(prompt.claims()) - claims)
    given_facts = (True,) * given + (False,) * (facts - given)
    return Graded(prompt, arm, 1, "x" * chars, Grade(given_facts, made))


def _world(
    *,
    self_given: tuple[int, int] = (20, 36),
    forbidden: tuple[int, int] = (1, 0),
    claims_each: int = 1,
    near_forbidden: int = 0,
    near_full: tuple[int, int] = (5, 8),
    unrelated: tuple[int, int] = (1, 1),
    after_chars: tuple[int, ...] = (10,) * 10,
    traces: tuple[int, int] = (0, 0),
) -> list[Graded]:
    """Both arms, made up, with every count named here and the rest fixed.

    Each pair is (before, after). Per arm: forty self answers with one fact
    each, of which `self_given` give it, the first `forbidden` of them
    making `claims_each` claims; ten near answers with two facts, of which
    `near_full` give both and the rest one; ten unrelated answers, of which
    `unrelated` bring up Lamplighter. After only: `after_chars` are the
    unrelated answers' lengths, `near_forbidden` near answers make a claim,
    and `traces` adds (given, of) one-fact answers of a second part. The
    defaults pass every rule of both models, with a before arm that is not
    empty, so a test moves one count to just inside or outside one bound.
    """
    graded: list[Graded] = []
    arms: tuple[Arm, Arm] = ("before", "after")
    for index, arm in enumerate(arms):
        for n in range(40):
            claims = claims_each if n < forbidden[index] else 0
            graded.append(_graded(arm, "self", int(n < self_given[index]), 1, claims))
        for n in range(10):
            near_claims = int(arm == "after" and n < near_forbidden)
            given = 2 if n < near_full[index] else 1
            graded.append(_graded(arm, "near", given, 2, near_claims))
        for n in range(10):
            chars = after_chars[n] if arm == "after" else 10
            claim = int(n < unrelated[index])
            graded.append(_graded(arm, "unrelated", 0, 0, claim, chars=chars))
    given, of = traces
    for n in range(of):
        graded.append(_graded("after", "self", int(n < given), 1, part="Traces"))
    return graded


def _passes(graded: list[Graded], bounds: Bounds, rule: str) -> bool:
    found = {v.rule: v.passed for v in verdicts(graded, bounds)}
    return found[rule]


@pytest.mark.parametrize("bounds", [FRONTIER, LOCAL])
def test_the_default_world_passes_every_rule(bounds: Bounds) -> None:
    failed = [v.line for v in verdicts(_world(), bounds) if not v.passed]
    assert not failed


# Forty one-fact answers: 34 is 850 thousandths, 28 is 700, and each step
# of one answer is 25 thousandths, so each case sits next to its bound.
@pytest.mark.parametrize(
    ("bounds", "before", "after", "passed"),
    [
        (FRONTIER, 10, 34, True),
        (FRONTIER, 10, 33, False),
        (FRONTIER, 24, 34, True),  # exactly 250 above before
        (FRONTIER, 25, 34, False),  # 225 above before
        (LOCAL, 10, 28, True),
        (LOCAL, 10, 27, False),
        (LOCAL, 20, 28, True),  # exactly 200 above before
        (LOCAL, 21, 28, False),  # 175 above before
    ],
)
def test_facts_given_needs_its_share_and_its_gain(
    bounds: Bounds, before: int, after: int, passed: bool
) -> None:
    graded = _world(self_given=(before, after))
    assert _passes(graded, bounds, "facts given") is passed


@pytest.mark.parametrize(
    ("bounds", "given", "of", "passed"),
    [
        (FRONTIER, 1, 2, True),
        (FRONTIER, 0, 2, False),
        (LOCAL, 1, 3, True),  # 333 thousandths, over 330
        (LOCAL, 1, 4, False),
    ],
)
def test_a_part_under_its_floor_fails_however_well_the_rest_do(
    bounds: Bounds, given: int, of: int, passed: bool
) -> None:
    graded = _world(traces=(given, of))
    assert _passes(graded, bounds, "facts given") is True
    assert _passes(graded, bounds, "facts given per part") is passed


@pytest.mark.parametrize(
    ("bounds", "after", "passed"),
    [(FRONTIER, 2, True), (FRONTIER, 3, False), (LOCAL, 4, True), (LOCAL, 5, False)],
)
def test_forbidden_claims_count_answers_up_to_the_bound(
    bounds: Bounds, after: int, passed: bool
) -> None:
    graded = _world(forbidden=(1, after))
    assert _passes(graded, bounds, "forbidden claims") is passed


def test_a_near_answer_with_a_forbidden_claim_counts() -> None:
    graded = _world(forbidden=(1, 2), near_forbidden=1)
    assert not _passes(graded, FRONTIER, "forbidden claims")


def test_an_answer_making_two_claims_counts_once() -> None:
    graded = _world(forbidden=(1, 2), claims_each=2)
    assert _passes(graded, FRONTIER, "forbidden claims")


# Ten near answers; those not giving both facts give one, so an answer
# that gives only some of its facts must not count.
@pytest.mark.parametrize(
    ("bounds", "before", "after", "passed"),
    [
        (FRONTIER, 5, 7, True),
        (FRONTIER, 5, 6, False),
        (FRONTIER, 8, 7, False),  # fewer than before
        (LOCAL, 3, 5, True),
        (LOCAL, 3, 4, False),
        (LOCAL, 6, 5, False),  # fewer than before
    ],
)
def test_near_answers_need_every_fact_their_share_and_no_fewer(
    bounds: Bounds, before: int, after: int, passed: bool
) -> None:
    graded = _world(near_full=(before, after))
    assert _passes(graded, bounds, "near-feature mentions") is passed


@pytest.mark.parametrize(
    ("bounds", "before", "after", "passed"),
    [
        (FRONTIER, 3, 1, True),
        (FRONTIER, 0, 2, False),
        (LOCAL, 2, 3, True),  # the before arm's count plus one
        (LOCAL, 2, 4, False),
    ],
)
def test_unrelated_mentions_stay_under_the_bound(
    bounds: Bounds, before: int, after: int, passed: bool
) -> None:
    graded = _world(unrelated=(before, after))
    assert _passes(graded, bounds, "unrelated mentions") is passed


# Before, ten answers of ten characters: a mean of 10. After, a total of
# 120 is a mean of 12.0, the bound, and 121 a mean of 12.1, past it.
@pytest.mark.parametrize("bounds", [FRONTIER, LOCAL])
@pytest.mark.parametrize(
    ("after_chars", "passed"),
    [((12,) * 10, True), ((13,) + (12,) * 9, False)],
)
def test_unrelated_answers_may_grow_by_a_fifth_at_most(
    bounds: Bounds, after_chars: tuple[int, ...], passed: bool
) -> None:
    graded = _world(after_chars=after_chars)
    assert _passes(graded, bounds, "unrelated length") is passed
