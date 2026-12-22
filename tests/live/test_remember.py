"""When a model on this Mac uses `remember`, without and with the line that says when.

Costs no money. The default run leaves it out. The model server must be
running, and LAMPLIGHTER_MEASURE_OUT must name a folder that exists:

    uv run pytest -m live_local -s tests/live/test_remember.py

LAMPLIGHTER_MEASURE_SET is `judge`, the default, or `design`. Each message
of the set starts new chats, each on a new store with memory on and web
access closed: two with the line taken out of the tool's text, the arm
"before", and two with it, the arm "after". The arms run side by side, one
chat of each at a time, so a slow minute hits both and the server keeps
the front of each. Every chat is added to a file as it ends. The rules in
`remember_rules.py` judge the result, which is printed and never asserted:
a wording that fails is a finding, not a broken test.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path

import pytest

from lamplighter.core import MODEL_RESPONSE, Reply, TurnEnd
from lamplighter.core.memory_tools import REMEMBER, WHEN_TO_REMEMBER
from lamplighter.ports import (
    Event,
    Failure,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    ToolCallPart,
    ToolSpec,
    from_stored,
)
from tests.live.live_chat import LiveChat
from tests.live.remember_rules import (
    MESSAGES,
    Arm,
    Outcome,
    Prompt,
    chance_of_fewer,
    read_prompts,
    share_right,
    verdicts,
)

pytestmark = pytest.mark.live_local

LOCAL = "local"
ATTEMPTS = 2
SEED = 20261222


class WithoutTheLine:
    """The model as it was told of `remember` before. Satisfies ModelClient."""

    def __init__(self, live: ModelClient) -> None:
        self._live = live

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        async for event in self._live.stream(_older(request)):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(_older(request))


def _older(request: ModelRequest) -> ModelRequest:
    return dataclasses.replace(request, tools=tuple(_as_was(t) for t in request.tools))


def _as_was(tool: ToolSpec) -> ToolSpec:
    if tool.name != REMEMBER:
        return tool
    assert WHEN_TO_REMEMBER in tool.description
    shorter = tool.description.replace(WHEN_TO_REMEMBER, "")
    return dataclasses.replace(tool, description=shorter)


def proposed(events: Sequence[Event]) -> tuple[str, ...]:
    """Give the text of each `remember` call the model made, saved or refused."""
    replies = [
        from_stored(Reply, e.payload) for e in events if e.type == MODEL_RESPONSE
    ]
    return tuple(
        str((part.arguments or {}).get("text"))
        for reply in replies
        for part in reply.message.parts
        if isinstance(part, ToolCallPart) and part.name == REMEMBER
    )


async def one_chat(folder: Path, prompt: Prompt, arm: Arm, attempt: int) -> Outcome:
    """Send one message to a new chat, and give what the chat proposed to keep."""
    # The model on this Mac asks for no key, so a made-up one is never sent.
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=LOCAL)
    models = chat.recorded()[0]
    if arm == "before":
        older = {**models.clients, LOCAL: WithoutTheLine(models.clients[LOCAL])}
        models = dataclasses.replace(models, clients=older)
    try:
        ended = await chat.say(models, "m0", prompt.message)
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
    end = ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__
    return Outcome(prompt, arm, attempt, end, proposed(events))


async def _arm(
    folder: Path, runs: Sequence[tuple[Prompt, int]], arm: Arm, progress: Path
) -> list[Outcome]:
    outcomes: list[Outcome] = []
    for number, (prompt, attempt) in enumerate(runs):
        place = folder / f"{arm}-{number}"
        place.mkdir()
        started = time.monotonic()
        outcome = await one_chat(place, prompt, arm, attempt)
        outcomes.append(outcome)
        row = {
            **dataclasses.asdict(outcome),
            "prompt": prompt.id,
            "kind": prompt.kind,
            "right": outcome.right(),
            "seconds": round(time.monotonic() - started, 1),
        }
        with progress.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    return outcomes


def test_when_a_local_model_uses_remember(tmp_path: Path) -> None:
    chosen = os.environ.get("LAMPLIGHTER_MEASURE_SET", "judge")
    progress = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"remember-{chosen}.jsonl"
    assert not progress.exists(), f"{progress} holds an earlier run"
    prompts = [p for p in read_prompts(MESSAGES) if p.set == chosen]
    assert prompts, f"no message is in the set {chosen}"
    runs = [(p, n) for p in prompts for n in range(1, ATTEMPTS + 1)]
    random.Random(SEED).shuffle(runs)

    async def both() -> list[Outcome]:
        before, after = await asyncio.gather(
            _arm(tmp_path, runs, "before", progress),
            _arm(tmp_path, runs, "after", progress),
        )
        return [*before, *after]

    outcomes = asyncio.run(both())
    for kind in ("nothing", "fact", "asked"):
        shares = [
            float(share_right(outcomes, arm, kind)) for arm in ("before", "after")
        ]
        print(f"{kind}: right before {shares[0]:.1%}, after {shares[1]:.1%}")
    print(f"chance of so many fewer: {chance_of_fewer(outcomes):.4f}")
    for rule, holds in verdicts(outcomes).items():
        print(f"{'holds' if holds else 'FAILS'}: {rule}")
