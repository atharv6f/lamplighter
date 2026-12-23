"""Each model is told its own name, whichever model a run is given."""

import asyncio
import dataclasses

from lamplighter.core import run_turn
from lamplighter.core.prompt_front import model_text
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import ModelRequest, TextPart, Usage
from tests.ladder_kit import DOWN, FRONTIER, LADDER, LOCAL, SteeredHealth, private
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, ScriptedReply
from tests.run_history import SESSION, inbound

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
HERE = "The model answering now is Made-up Tiny, which runs on this Mac."
AWAY = (
    "The model answering now is made-up-1, which runs at a provider and not on"
    " this Mac."
)
# The ladder with the name a person knows its model on this Mac by.
NAMED = dataclasses.replace(
    LADDER,
    models=tuple(
        dataclasses.replace(entry, label="Made-up Tiny")
        if entry.name == LOCAL
        else entry
        for entry in LADDER.models
    ),
)


def answers(request: ModelRequest) -> ScriptedReply:
    del request
    return ScriptedReply((TextPart(text="Done."),), "end", USAGE)


class Chat:
    """One chat on the ladder's two models, whose model on this Mac can go down."""

    def __init__(self) -> None:
        self.model = ModelByRequest(answers)
        self.local = SteeredHealth()
        self.loop: Loop = in_memory(self.model)
        self.loop.health = {LOCAL: self.local, FRONTIER: SteeredHealth()}
        self.sent = 0

    async def says(self, spec: RunSpec) -> tuple[str, ...]:
        """Send one message, and give the system texts its request was sent with."""
        self.sent += 1
        await self.loop.inbox.accept(inbound(f"m{self.sent}", "Which model is this?"))
        models = {LOCAL: self.model, FRONTIER: self.model}
        deps = dataclasses.replace(self.loop.deps, models=models)
        await run_turn(SESSION, spec, deps)
        assert len(self.model.requests) == self.sent
        return self.model.requests[-1].system


def test_a_model_on_this_mac_is_told_the_name_a_person_knows_it_by() -> None:
    local, frontier = NAMED.models
    assert model_text(local).startswith(HERE)
    assert model_text(frontier).startswith(AWAY)
    # With no such name, it is told the one its server calls it by.
    bare = dataclasses.replace(local, label=None)
    assert "made-up-local, which runs on this Mac" in model_text(bare)


def test_a_backup_that_takes_over_is_told_its_own_name_and_not_the_first_ones() -> None:
    async def scenario() -> None:
        chat = Chat()
        first = await chat.says(NAMED)
        chat.local.answer = DOWN
        second = await chat.says(NAMED)
        chat.local.answer = None
        third = await chat.says(NAMED)
        assert first[-1].startswith(HERE)
        assert second[-1].startswith(AWAY)
        # The same bytes as before the switch, so what the first model's
        # server kept of them is read again.
        assert third == first
        assert second[:-1] == first[:-1]

    asyncio.run(scenario())


def test_a_private_message_is_answered_by_a_model_told_it_is_on_this_mac() -> None:
    async def scenario() -> None:
        # Not private, the chat starts on the model at a provider.
        paid_first = dataclasses.replace(
            NAMED,
            routes=(
                NAMED.routes[0],
                dataclasses.replace(NAMED.routes[1], models=(FRONTIER, LOCAL)),
            ),
        )
        chat = Chat()
        assert (await chat.says(paid_first))[-1].startswith(AWAY)
        assert (await chat.says(private(paid_first)))[-1].startswith(HERE)

    asyncio.run(scenario())
