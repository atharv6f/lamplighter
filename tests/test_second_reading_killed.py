"""A change on an own page after outside text, with a kill at every write around it.

Your words are read again before the change. Whatever write the kill falls on, a no
changes nothing, a yes makes it once at most, and an answer that was saved is not asked
for again.
"""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core.harness_texts import SECOND_READING_SYSTEM
from lamplighter.ports import ModelRequest, ReasoningPart, TextPart, ToolEntry
from tests.kill_kit import INTERRUPTED_ANSWERS
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.question_kit import (
    DONE,
    USAGE,
    Joined,
    Scene,
    asks,
    of_type,
    page,
    put,
    scene_of,
    typed,
)
from tests.run_history import SPEC
from tests.test_job_sends_killed import killed_at

SPEC_WITH_YOU = dataclasses.replace(SPEC, asks_you=True)


class OwnPages(Joined):
    """The joined tools, with `put` as a change on one of Lamplighter's own pages."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return tuple(
            dataclasses.replace(entry, own_pages=entry.spec.name == "put")
            for entry in super().list_tools()
        )


def scene_with(asked: bool) -> Scene:
    """A model that reads a page, makes a change, and says `asked` of your words."""

    def reply(request: ModelRequest) -> ScriptedReply:
        if request.system == (SECOND_READING_SYSTEM,):
            thought = ReasoningPart("They say so.", "made-up", {})
            said = TextPart(text="yes" if asked else "no")
            return ScriptedReply((thought, said), "end", USAGE)
        turns = (asks(page()), asks(put("answers", "short")))
        made = assistant_turns(request)
        return turns[made] if made < len(turns) else DONE

    scene = scene_of()
    tools = OwnPages(scene.tools.world, scene.tools.scripted)
    loop = in_memory(ModelByRequest(reply), scene.loop.clock, tools)
    scene = dataclasses.replace(scene, loop=loop, tools=tools)
    asyncio.run(scene.say(typed("1", "Read the page.", "2026-01-05T09:00:00.000Z")))
    return scene


def run(scene: Scene) -> None:
    """Have a process take the chat as far as it goes."""
    asyncio.run(scene.turn(SPEC_WITH_YOU))


def readings(scene: Scene) -> int:
    """Count how often the model was asked about your words."""
    model = scene.loop.model
    assert isinstance(model, ModelByRequest)
    return sum(each.system == (SECOND_READING_SYSTEM,) for each in model.requests)


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("asked", [False, True], ids=["no", "yes"])
def test_a_kill_at_any_write_keeps_the_answer_to_your_words_read_again(
    asked: bool, after: bool
) -> None:
    scene = scene_with(asked)
    made = killed_at(scene.loop, 0, after)
    run(scene)
    assert readings(scene) == 1
    asked_twice: list[int] = []
    for at in range(1, len(made) + 1):
        scene = scene_with(asked)
        killed_at(scene.loop, at, after)
        with pytest.raises(KeyboardInterrupt):
            run(scene)
        run(scene)
        events = asyncio.run(scene.events())
        (saved,) = of_type(events, "second_reading")
        assert saved.payload["asked"] is asked, at
        told = of_type(events, "tool_result")[-1].payload.get("harness")
        # After a kill while the change is made, the model is told it was cut off.
        cut_off = asked and told in INTERRUPTED_ANSWERS
        may_be = (0, 1) if cut_off else (int(asked),)
        assert len(scene.world.changed) in may_be, (at, told)
        (ended,) = of_type(events, "run_end")
        assert ended.payload["reason"] == "done", at
        if readings(scene) > 1:
            asked_twice.append(at)
    # Only a kill before the answer is saved has it asked for a second time.
    assert len(asked_twice) == (0 if after else 1)
