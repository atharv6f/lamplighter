"""Each model is told its own name, whichever model a run is given."""

import asyncio
import dataclasses

from lamplighter.core import run_turn
from lamplighter.core.prompt_front import Front, front_texts, texts_for
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_front import after_a_switch, shared_texts
from lamplighter.ports import ModelRequest, TextPart, Usage
from tests.ladder_kit import DOWN, FRONTIER, LADDER, LOCAL, SteeredHealth, kept_here
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, ScriptedReply
from tests.run_history import SESSION, History, inbound

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
HERE = "- Models: The model answering now is Made-up Tiny, which runs on this Mac."
AWAY = (
    "- Models: The model answering now is made-up-1, which runs at a provider and"
    " not on this Mac."
)
# What a model is told last in a chat that another model has answered in.
SWITCHED = (
    "The model answering now is {}. When the user asks which model this is, give"
    " this name. Some earlier replies in this conversation are from another model."
)
# Standing instructions that hold the words the facts keep the name's place with.
YOURS = "Write {model_in_use} where a template needs it."
# The ladder with the system texts of a chat, and the name a person knows its
# model on this Mac by.
NAMED = dataclasses.replace(
    LADDER,
    system_texts=front_texts("You are a made-up helper.", YOURS, ()),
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


def told(texts: tuple[str, ...]) -> str:
    """Give the line of the facts that is about models."""
    lines = [line for text in texts for line in text.splitlines()]
    (line,) = [one for one in lines if one.startswith("- Models:")]
    return line


def answered_by(model: object, *words: TextPart) -> History:
    """Give a chat whose one request went to `model`, which replied with `words`."""
    history = History().start("hello")
    history.add("model_request", {"deadline_ms": 600_000, "model": model})
    history.reply(*words)
    return history


def test_a_model_on_this_mac_is_told_the_name_a_person_knows_it_by() -> None:
    local, frontier = NAMED.models
    assert told(texts_for(NAMED.system_texts, local)).startswith(HERE)
    assert told(texts_for(NAMED.system_texts, frontier)).startswith(AWAY)
    # With no such name, it is told the one its server calls it by.
    bare = dataclasses.replace(local, label=None)
    line = told(texts_for(NAMED.system_texts, bare))
    assert "made-up-local, which runs on this Mac" in line


def test_only_the_facts_change_and_your_own_words_are_sent_as_written() -> None:
    texts = texts_for(NAMED.system_texts, NAMED.models[0])
    assert texts[:-1] == NAMED.system_texts[:-1]
    assert YOURS in texts[-3]
    assert "{model_in_use}" not in texts[-1]


def test_a_backup_that_takes_over_is_told_its_own_name_and_not_the_first_ones() -> None:
    async def scenario() -> None:
        chat = Chat()
        first = await chat.says(NAMED)
        chat.local.answer = DOWN
        second = await chat.says(NAMED)
        chat.local.answer = None
        third = await chat.says(NAMED)
        fourth = await chat.says(NAMED)
        assert told(first).startswith(HERE)
        assert told(second).startswith(AWAY)
        # Only the facts, which come last before a switch, name another model.
        assert second[:-2] == first[:-1]
        assert second[-1] == SWITCHED.format(
            "made-up-1, which runs at a provider and not on this Mac"
        )
        # The first model's texts stay as they were, and what is new comes
        # last, so what its server kept of them is read again.
        assert third[:-1] == first
        assert third[-1] == SWITCHED.format("Made-up Tiny, which runs on this Mac")
        assert fourth == third

    asyncio.run(scenario())


def test_only_a_reply_with_words_by_another_model_is_a_switch() -> None:
    local = NAMED.models[0]
    front = Front((), ("A made-up prompt.",))
    words = TextPart(text="I am made-up-1.")
    ours = answered_by(local.profile.model, words)
    unknown = answered_by(None, words)
    silent = answered_by("made-up-1")
    for history in (ours, unknown, silent):
        assert after_a_switch(front, history.events, local) == front
    theirs = answered_by("made-up-1", words)
    assert len(after_a_switch(front, theirs.events, local).system) == 2


def test_the_text_on_a_switch_is_not_among_those_every_chat_shares() -> None:
    local = NAMED.models[0]
    front = Front((), ("A made-up prompt.", "More of it."))
    chat = answered_by("made-up-1", TextPart(text="Hello."))
    switched = after_a_switch(front, chat.events, local)
    assert shared_texts(front, chat.events, local) == 2
    assert shared_texts(switched, chat.events, local) == 2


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
        assert told(await chat.says(paid_first)).startswith(AWAY)
        assert told(await chat.says(kept_here(paid_first))).startswith(HERE)

    asyncio.run(scenario())
