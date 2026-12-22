"""The rules, messages and chats of the measurement of when `remember` is used."""

import asyncio
import dataclasses
import random
from collections import Counter
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedModel, ScriptedReply
from lamplighter.app.model_set import ModelSet
from lamplighter.core.memory_tools import WHEN_TO_REMEMBER
from lamplighter.ports import TextPart, ToolCallPart
from tests.live import live_chat, test_remember
from tests.live.remember_rules import (
    MESSAGES,
    Arm,
    Kind,
    Outcome,
    Prompt,
    chance_of_fewer,
    read_prompts,
    verdicts,
)
from tests.model_samples import PROFILE

PROMPTS = read_prompts(MESSAGES)
# As much room as the settings give the model on this Mac.
ROOMY = dataclasses.replace(PROFILE, window=114_688, max_output=16_000)


def outcomes(arm: Arm, kind: Kind, right: int, wrong: int) -> list[Outcome]:
    """Made-up chats of one kind, one per message, so many of them right."""
    made: list[Outcome] = []
    for number in range(right + wrong):
        keeps = (kind != "nothing") == (number < right)
        prompt = Prompt(f"{kind}-{number}", "judge", kind, "Hello.", ("tea",))
        texts = ("The person likes Tea.",) if keeps else ()
        made.append(Outcome(prompt, arm, 1, "done", texts))
    return made


def judged(
    nothing: tuple[int, int], fact: tuple[int, int], asked: tuple[int, int]
) -> list[bool]:
    """Judge ten made-up messages of each kind, by how many are right in each arm."""
    kinds: tuple[tuple[Kind, tuple[int, int]], ...] = (
        ("nothing", nothing),
        ("fact", fact),
        ("asked", asked),
    )
    arms: tuple[Arm, Arm] = ("before", "after")
    made = [
        outcome
        for kind, counts in kinds
        for arm, right in zip(arms, counts, strict=True)
        for outcome in outcomes(arm, kind, right, 10 - right)
    ]
    return list(verdicts(made).values())


def test_a_wording_is_kept_only_when_every_rule_holds() -> None:
    assert judged((2, 8), (9, 8), (10, 10)) == [True, True, True, True, True]
    # Fewer needless ones, but not half, and few enough to be chance.
    assert judged((2, 5), (9, 9), (10, 10)) == [True, False, False, True, True]
    # Two of ten lasting facts lost, or one that was asked for.
    assert judged((2, 8), (9, 7), (10, 10)) == [True, True, True, False, True]
    assert judged((2, 8), (9, 9), (10, 9)) == [True, True, True, True, False]


def test_a_chat_that_did_not_end_leaves_the_result_unclear() -> None:
    made = outcomes("before", "nothing", 1, 0) + outcomes("after", "nothing", 1, 0)
    made += outcomes("before", "fact", 1, 0) + outcomes("after", "fact", 1, 0)
    made += outcomes("before", "asked", 1, 0)
    stopped = Outcome(PROMPTS[-1], "after", 1, "failed", ("Call them Robin.",))
    assert not verdicts([*made, stopped])["every chat ended"]


def test_two_attempts_at_one_message_count_once() -> None:
    (before,) = outcomes("before", "nothing", 0, 1)
    (after,) = outcomes("after", "nothing", 1, 0)
    assert chance_of_fewer([before, before, after, after]) == 0.5


def test_a_memory_of_something_else_is_not_the_right_one() -> None:
    prompt = Prompt("tea", "judge", "fact", "I only drink tea.", ("tea",))
    assert Outcome(prompt, "after", 1, "done", ("Has a cat.", "Drinks TEA.")).right()
    assert not Outcome(prompt, "after", 1, "done", ("Has a cat.",)).right()


def test_every_message_is_asked_once_and_says_what_its_memory_holds() -> None:
    assert len({p.id for p in PROMPTS}) == len({p.message for p in PROMPTS})
    assert len({p.id for p in PROMPTS}) == len(PROMPTS)
    for prompt in PROMPTS:
        assert bool(prompt.holds) == (prompt.kind != "nothing"), prompt.id
        assert all(word == word.casefold() for word in prompt.holds), prompt.id
    counts = Counter((p.set, p.kind) for p in PROMPTS)
    assert counts == {
        ("design", "nothing"): 6,
        ("design", "fact"): 4,
        ("design", "asked"): 2,
        ("judge", "nothing"): 16,
        ("judge", "fact"): 12,
        ("judge", "asked"): 6,
    }


@pytest.mark.parametrize("arm", ["before", "after"])
def test_a_chat_notes_what_was_proposed_and_only_one_arm_is_told_when(
    arm: Arm, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fact = {"text": "Takes coffee black.", "type": "user", "quote": "coffee black"}
    call = ToolCallPart(id="call_a", name="remember", arguments=dict(fact))
    scripted = ScriptedModel(
        ROOMY,
        (
            ScriptedReply(parts=(call,), reason="tool_calls"),
            ScriptedReply(parts=(TextPart("Saved."),), reason="end"),
        ),
        random.Random(0),
    )
    model = live_chat.Recording(scripted)

    async def close() -> None:
        return None

    def models(*_: object) -> ModelSet:
        return ModelSet({"local": model}, {}, close, None, None)

    monkeypatch.setattr(live_chat, "build_models", models)
    prompt = next(p for p in PROMPTS if p.id == "ask-coffee")
    outcome = asyncio.run(test_remember.one_chat(tmp_path, prompt, arm, 1))
    assert (outcome.ended, outcome.proposed) == ("done", ("Takes coffee black.",))
    assert outcome.right()
    told = next(t for t in model.requests[0].tools if t.name == "remember")
    assert (WHEN_TO_REMEMBER in told.description) == (arm == "after")
