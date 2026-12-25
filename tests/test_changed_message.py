"""A message you changed runs as if what it replaces had never been said."""

import asyncio
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.next_move import StartRun
from lamplighter.core.rebuilt_request import rebuilt_request
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sent_request import SentRequest
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    ModelRequest,
    TextPart,
    inbound_event_id,
)
from tests.loop_kit import Loop, in_memory, note_tools
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.run_history import (
    MAX_RECORD_BYTES,
    SESSION,
    SPEC,
    History,
    changed,
    inbound,
    row,
    stop,
)
from tests.test_connector_loading import (
    GRANTED,
    calls_then_ends,
    find,
    opening,
    results,
    tools,
)
from tests.test_image_messages import image, label
from tests.test_next_move import move
from tests.test_run_rules import DONE, calls, note
from tests.test_run_stops import CLOCKS, long_note, loop_with, start, types
from tests.waiting_clock import JumpingClock, settle


def noting(request: ModelRequest) -> ScriptedReply:
    """Note the number of replies so far, then answer, for each message in turn."""
    turn = assistant_turns(request)
    return calls(note(f"c{turn}", n=turn)) if turn % 2 == 0 else DONE


def chat(spec: RunSpec, *messages: Inbound) -> tuple[Loop, list[ModelRequest]]:
    """Give a chat in which each message was answered before the next was sent."""

    async def scenario() -> tuple[Loop, list[ModelRequest]]:
        clock = JumpingClock()
        model = ModelByRequest(noting)
        loop = in_memory(model, clock, note_tools(clock))
        for message in messages:
            accepted = await loop.inbox.accept(message)
            assert not isinstance(accepted, Failure), accepted
            assert isinstance(await run_turn(SESSION, spec, loop.deps), TurnEnd)
        return loop, model.requests

    return asyncio.run(scenario())


def events_of(loop: Loop) -> tuple[Event, ...]:
    return asyncio.run(loop.events(SESSION))


FIRST, SECOND = inbound("m1", "Note one."), inbound("m2", "Now note two.")


@pytest.mark.parametrize("before", [(), (FIRST,)], ids=["the first", "a later one"])
def test_the_model_reads_as_if_the_replaced_part_was_never_said(
    before: tuple[Inbound, ...],
) -> None:
    third = inbound("m3", "And three.")
    edit = changed("m4", "Note four instead.", of="m2")
    _, plain = chat(SPEC, *before, replace(edit, replaces=None))
    _, after = chat(SPEC, *before, SECOND, third, edit)
    # A run here makes two calls.
    assert after[-2:] == plain[-2:]
    assert len(after) == len(plain) + 4


def test_a_request_sent_after_a_change_is_built_again_as_it_was_sent() -> None:
    edit = changed("m4", "Note four instead.", of="m2")
    loop, requests = chat(SPEC, FIRST, SECOND, edit)
    events = events_of(loop)
    asked = [event for event in events if event.type == "model_request"]
    for event, sent in zip(asked, requests, strict=True):
        built = asyncio.run(rebuilt_request(loop.blobs, events, event))
        assert isinstance(built, SentRequest), built
        assert built.messages == sent.messages


def test_the_log_keeps_what_was_replaced_and_names_it() -> None:
    edit = changed("m3", "Note four instead.", of="m2")
    loop, _ = chat(SPEC, FIRST, SECOND, edit)
    said = [event for event in events_of(loop) if event.type == "user_message"]
    assert [event.payload.get("text") for event in said] == [
        "Note one.",
        "Now note two.",
        "Note four instead.",
    ]
    assert said[2].payload["replaces"] == said[1].event_id
    assert "replaces" not in said[1].payload


def test_an_image_after_a_change_is_numbered_by_the_images_still_shown() -> None:
    a, b, c = (image(name) for name in "abc")
    messages = (
        replace(FIRST, images=(a,)),
        replace(SECOND, images=(b,)),
        replace(changed("m3", "This one.", of="m2"), images=(c,)),
    )
    seeing = replace(SPEC.models[0].profile, images=True)
    spec = replace(SPEC, models=(replace(SPEC.models[0], profile=seeing),))
    _, requests = chat(spec, *messages)
    # Each run asks twice, and the last run's first request is the fifth.
    said = requests[4].messages[-1].parts
    assert said[:2] == (label(2), c)


def test_an_account_opened_in_a_replaced_run_is_closed_again() -> None:
    async def scenario() -> None:
        opens = calls_then_ends((opening("call_1", "notes"),), (find("call_2"),))
        finds = calls_then_ends((find("call_3"),))

        def choose(request: ModelRequest) -> ScriptedReply:
            said = request.messages[0].parts[-1]
            assert isinstance(said, TextPart)
            reply = finds(request) if "again" in said.text else opens(request)
            assert isinstance(reply, ScriptedReply)
            return reply

        loop = in_memory(ModelByRequest(choose), tools=tools())
        for message in (FIRST, changed("m2", "Look again.", of="m1")):
            await loop.inbox.accept(message)
            await run_turn(SESSION, GRANTED, loop.deps)
        *_, used, after = results(await loop.events(SESSION))
        assert used["text"] == "A made-up answer."
        assert after["is_error"] is True

    asyncio.run(scenario())


def test_a_change_sent_while_a_tool_runs_stops_it_and_starts_its_own_run() -> None:
    async def scenario() -> None:
        loop, _, model = loop_with(long_note(600), calls(note("c1")), DONE)
        task = await start(loop)
        await CLOCKS[-1].advance(10)
        await loop.inbox.accept(changed("n2", "Never mind.", of="n1"))
        loop.running.ask_stop(SESSION)
        await settle()
        ended = task.result()
        assert isinstance(ended, TurnEnd) and ended.reason == "cancelled"
        # The message still waits: it's not used up as a stop is.
        assert [each.inbound.native_id for each in await loop.pending()] == ["n2"]
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done"
        assert len(model.requests[-1].messages) == 1
        assert types(await loop.events(SESSION)).count("run_started") == 2

    asyncio.run(scenario())


# Which rows are used up together.

EDIT = row(4, changed("n4", "Better.", of="m1"))


def answered() -> History:
    history = History().start()
    history.answered()
    return history


def test_a_changed_message_joins_no_run_that_others_start() -> None:
    before, after = row(3, inbound("n3")), row(5, inbound("n5"))
    assert move(answered(), (before, EDIT)) == StartRun((before,), False)
    # A message sent after it goes on from it, so they start one run.
    assert move(answered(), (EDIT, after)) == StartRun((EDIT, after), False)


def test_an_open_run_ends_for_a_changed_message_as_for_a_stop() -> None:
    history = History().start()
    assert move(history, (EDIT,)) == move(history, (row(4, stop("s4")),))
    assert move(history, (row(3, inbound("n3")), EDIT)) == move(history, (EDIT,))


def test_only_a_message_replaces_another() -> None:
    of = inbound_event_id("terminal", "m1")
    inbox = InMemoryInbox(MAX_RECORD_BYTES)
    for wrong in (replace(stop("s1"), replaces=of), changed("m2", "x", of="m1")):
        bad = replace(wrong, replaces="") if wrong.kind == "message" else wrong
        refused = asyncio.run(inbox.accept(bad))
        assert isinstance(refused, Failure) and refused.kind == "invalid_input"
    accepted = asyncio.run(inbox.accept(changed("m2", "x", of="m1")))
    assert not isinstance(accepted, Failure)
