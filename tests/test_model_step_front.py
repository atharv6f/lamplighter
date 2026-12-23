"""The front and the hints of the model step's requests, over a long run."""

import asyncio
from dataclasses import replace

from lamplighter.adapters import ScriptedReply
from lamplighter.core import NamedModel, TurnEnd, prompt_limit, run_turn
from lamplighter.core.cache_hints import hints_for
from lamplighter.core.context_build import shown_under
from lamplighter.core.prompt_front import Front, model_text
from lamplighter.core.token_estimate import front_bytes, messages_bytes
from lamplighter.ports import (
    Failure,
    ModelRequest,
    TextPart,
    ToolCallPart,
    Usage,
    saved_json,
    to_plain,
)
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.run_history import SESSION, SPEC, inbound

STEPS = 50
USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
(MODEL,) = SPEC.models
# A model that may mark four places, and a run long enough for 50 steps.
HINTING = replace(
    SPEC,
    models=(NamedModel(MODEL.name, replace(MODEL.profile, cache_hints=4), None),),
    system_texts=("You are a made-up helper.", "A made-up second text."),
    max_steps=STEPS,
)

LIMIT = prompt_limit(
    MODEL.profile.window, HINTING.model_max_output, HINTING.context.max_prompt_tokens
)


def fifty_steps(request: ModelRequest) -> ScriptedReply:
    """Wait a second and ask the time, 49 times, then answer.

    The wait moves the clock, so each result differs and no call repeats.
    """
    turn = assistant_turns(request)
    if turn < STEPS - 1:
        wait = ToolCallPart(id=f"wait_{turn}", name="wait", arguments={"seconds": 1})
        time = ToolCallPart(id=f"time_{turn}", name="current_time", arguments={})
        return ScriptedReply((wait, time), "tool_calls", USAGE)
    return ScriptedReply((TextPart(text="Done."),), "end", USAGE)


def test_every_request_of_a_long_run_has_the_same_front_and_its_hints() -> None:
    async def scenario() -> None:
        model = ModelByRequest(fifty_steps)
        loop = in_memory(model)
        accepted = await loop.inbox.accept(inbound("n1", "Tell me the time."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, HINTING, loop.deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        assert len(model.requests) == STEPS
        # The front is the same, byte for byte, at every step, so the
        # provider's store of it holds.
        fronts = {
            saved_json(to_plain((request.system, request.tools)))
            for request in model.requests
        }
        assert len(fronts) == 1
        assert model.requests[0].system == (
            *HINTING.system_texts,
            model_text(HINTING.models[0]),
        )
        events = await loop.events(SESSION)
        saved = [event.payload for event in events if event.type == "model_request"]
        shown = shown_under(
            Front(model.requests[0].tools, model.requests[0].system),
            HINTING.context,
            LIMIT,
        )
        for index, (request, payload) in enumerate(
            zip(model.requests, saved, strict=True)
        ):
            assert request.cache_hints == hints_for(
                4,
                (len(request.system), len(request.system)),
                len(request.messages),
                ("five_minutes", "five_minutes"),
            )
            size = front_bytes(request.tools, request.system)
            assert payload["size_bytes"] == size + messages_bytes(request.messages)
            # The output asked for and the hints are saved as sent, so the
            # request can be sent again whole.
            assert payload["max_output"] == request.max_output
            assert payload["cache_hints"] == [to_plain(h) for h in request.cache_hints]
            assert payload["cache_hints"] != []
            # The first request lists the text it is shown under, and the
            # others name it by the hash alone.
            listed = [to_plain(shown.handle)] if index == 0 else []
            assert payload["blobs"] == listed
            assert payload["built_under"] == shown.handle.sha256
        # The blob holds that text, so the front can be read back.
        held = await loop.blobs.get(shown.handle)
        assert held == shown.text.encode("utf-8")
        # The last request has three hints: after the second system text,
        # on the third message from the end and on the last.
        assert len(model.requests[-1].cache_hints) == 3

    asyncio.run(scenario())
