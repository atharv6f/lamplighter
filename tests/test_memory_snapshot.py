"""A session's memory index: saved once at its first run, and sent in every prompt."""

import asyncio
import dataclasses
import hashlib
from pathlib import Path

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryMemoryStore
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.capture_set import Rebuild, run_requests
from lamplighter.app.config import load_config
from lamplighter.core import (
    Front,
    MemorySettings,
    RunSpec,
    TurnEnd,
    harness_texts,
    run_turn,
    session_front,
)
from lamplighter.core.memory_index import memory_index
from lamplighter.core.prompt_front import model_text
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    Event,
    Failure,
    MemoryItem,
    ModelRequest,
    StoredItems,
    TextPart,
    ToolCallPart,
    Usage,
)
from tests.loop_kit import Loop, in_memory
from tests.memory_kit import item
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_bench_trial import DONE, Trial, playing, quick_settings, saved_events
from tests.waiting_clock import JumpingClock

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
MEMORY = MemorySettings(
    enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
)
ON = dataclasses.replace(SPEC, memory=MEMORY)
FISH = item()
TEA = item("m-0c41aa9e27d3", "Sam prefers tea to coffee after noon.")
LETTER = item("m-4d4d4d4d4d4d", "Sam's scan moved to Monday.", private=True)
CALL = ToolCallPart(id="c1", name="current_time", arguments={})

# The system texts of a request, before the session's memory index.
SENT_TEXTS = (*SPEC.system_texts, model_text(SPEC.models[0]))


class Recorder:
    """A model that answers each request in turn and keeps every request it got."""

    def __init__(self, *turns: ScriptedReply) -> None:
        self.requests: list[ModelRequest] = []
        self._turns = iter(turns)

    def choose(self, request: ModelRequest) -> ScriptedReply:
        self.requests.append(request)
        return next(self._turns)


class Unreadable(InMemoryMemoryStore):
    """A memory store whose items cannot be read."""

    async def items(self) -> StoredItems | Failure:
        return Failure(
            kind="unavailable",
            effect="none",
            message="The memory folder cannot be read.",
            source="test",
        )


def answer(text: str = "Done.") -> ScriptedReply:
    return ScriptedReply((TextPart(text=text),), "end", USAGE)


async def loop_with(recorder: Recorder, *saved: MemoryItem) -> Loop:
    loop = in_memory(ModelByRequest(recorder.choose), JumpingClock())
    for each in saved:
        assert await loop.memory.put(each) is None
    return loop


async def one_run(loop: Loop, native_id: str, spec: RunSpec = ON) -> tuple[Event, ...]:
    await loop.inbox.accept(inbound(native_id, "Hello."))
    ended = await run_turn(SESSION, spec, loop.deps)
    assert isinstance(ended, TurnEnd), ended
    assert ended.reason == "done", ended
    return await loop.events(SESSION)


def snapshots(events: tuple[Event, ...]) -> list[Event]:
    return [event for event in events if event.type == "memory_snapshot"]


def test_the_first_run_saves_the_index_before_run_started() -> None:
    async def scene() -> tuple[Event, ...]:
        return await one_run(await loop_with(Recorder(answer()), FISH, TEA), "m1")

    events = asyncio.run(scene())
    assert [event.type for event in events[:4]] == [
        "session_started",
        "memory_snapshot",
        "run_started",
        "user_message",
    ]
    snapshot, started = events[1], events[2]
    assert snapshot.run_id == started.run_id
    built = memory_index((TEA, FISH), 2_000, False, 2)
    assert snapshot.payload == {
        "text": built.text,
        "listed": list(built.listed),
        "more": 0,
        "hash": hashlib.sha256(built.text.encode("utf-8")).hexdigest(),
        "private": False,
        "budget_tokens": 2_000,
    }
    # Both are about the person and confirmed at once, so the id decides.
    assert built.listed == (TEA.id, FISH.id)


def test_every_request_of_the_session_ends_with_the_same_index() -> None:
    recorder = Recorder(
        ScriptedReply((CALL,), "tool_calls", USAGE), answer(), answer("Again.")
    )

    async def scene() -> tuple[Event, ...]:
        loop = await loop_with(recorder, FISH)
        await one_run(loop, "m1")
        # A fact saved between the runs is not in this session's index.
        assert await loop.memory.put(TEA) is None
        return await one_run(loop, "m2")

    events = asyncio.run(scene())
    (snapshot,) = snapshots(events)
    text = snapshot.payload["text"]
    assert isinstance(text, str) and FISH.text in text and TEA.text not in text
    assert len(recorder.requests) == 3
    for request in recorder.requests:
        assert request.system == (*SENT_TEXTS, text)


def test_with_memory_off_nothing_is_read_or_saved_and_the_front_is_as_before() -> None:
    recorder = Recorder(answer())

    async def scene() -> tuple[Event, ...]:
        loop = await loop_with(recorder, FISH)
        loop.memory = Unreadable()
        return await one_run(loop, "m1", SPEC)

    events = asyncio.run(scene())
    assert snapshots(events) == []
    assert [event.type for event in events[:3]] == [
        "session_started",
        "run_started",
        "user_message",
    ]
    assert recorder.requests[0].system == SENT_TEXTS


def test_an_empty_memory_gives_an_empty_snapshot_and_no_text_in_the_front() -> None:
    recorder = Recorder(answer())

    async def scene() -> tuple[Event, ...]:
        return await one_run(await loop_with(recorder), "m1")

    (snapshot,) = snapshots(asyncio.run(scene()))
    assert snapshot.payload["text"] == ""
    assert snapshot.payload["hash"] == hashlib.sha256(b"").hexdigest()
    assert recorder.requests[0].system == SENT_TEXTS


def test_a_private_session_lists_private_items_and_an_ordinary_one_never() -> None:
    async def scene(spec: RunSpec) -> Event:
        loop = await loop_with(Recorder(answer()), FISH, LETTER)
        await loop.inbox.accept(inbound("m1", "Hello."))
        # The made-up model's calls leave this Mac, so a private run ends
        # without one. Its snapshot is saved first all the same.
        await run_turn(SESSION, spec, loop.deps)
        (snapshot,) = snapshots(await loop.events(SESSION))
        return snapshot

    ordinary = asyncio.run(scene(ON))
    assert ordinary.payload["listed"] == [FISH.id]
    assert ordinary.payload["private"] is False
    private = asyncio.run(scene(dataclasses.replace(ON, private=True)))
    assert private.payload["listed"] == [FISH.id, LETTER.id]
    assert private.payload["private"] is True


def test_private_runs_of_a_session_have_an_index_and_its_other_runs_another() -> None:
    recorder = Recorder(answer(), answer("Again."))
    private = dataclasses.replace(ON, private=True)

    async def scene() -> tuple[Event, ...]:
        loop = await loop_with(recorder, FISH, LETTER)
        await one_run(loop, "m1")
        # As above, a private run here ends without a call. Two are asked
        # for, and the second finds the first one's index.
        for native_id in ("m2", "m3"):
            await loop.inbox.accept(inbound(native_id, "Hello."))
            await run_turn(SESSION, private, loop.deps)
        return await one_run(loop, "m4")

    events = asyncio.run(scene())
    ordinary, only_private = snapshots(events)
    assert (ordinary.payload["private"], only_private.payload["private"]) == (
        False,
        True,
    )
    assert only_private.payload["listed"] == [FISH.id, LETTER.id]
    # The run after them, with Private off, never sends the private fact.
    assert len(recorder.requests) == 2
    for request in recorder.requests:
        assert request.system == (*SENT_TEXTS, ordinary.payload["text"])
    starts = [place for place, e in enumerate(events) if e.type == "run_started"]
    front = Front(tools=(), system=())
    given = [session_front(front, events[: place + 1]).system for place in starts]
    first, second = ordinary.payload["text"], only_private.payload["text"]
    assert given == [(first,), (second,), (second,), (first,)]


def test_memory_that_cannot_be_read_gives_an_empty_index_and_one_notice() -> None:
    recorder = Recorder(answer())

    async def scene() -> tuple[tuple[Event, ...], tuple[str, ...]]:
        loop = await loop_with(recorder)
        loop.memory = Unreadable()
        events = await one_run(loop, "m1")
        due = await loop.outbox.due()
        assert not isinstance(due, Failure)
        return events, tuple(out.text for out in due if out.kind == "notice")

    events, notices = asyncio.run(scene())
    (snapshot,) = snapshots(events)
    assert snapshot.payload["failed"] == "unavailable"
    assert (snapshot.payload["text"], snapshot.payload["listed"]) == ("", [])
    assert notices == (harness_texts.MEMORY_UNREAD_NOTICE,)
    assert recorder.requests[0].system == SENT_TEXTS


def test_a_rehearsal_whose_memory_cannot_be_read_sends_no_notice() -> None:
    async def scene() -> tuple[tuple[Event, ...], int]:
        loop = await loop_with(Recorder(answer()))
        loop.memory = Unreadable()
        shadow = dataclasses.replace(ON, kind="shadow")
        events = await one_run(loop, "m1", shadow)
        due = await loop.outbox.due()
        assert not isinstance(due, Failure)
        return events, len(due)

    events, due = asyncio.run(scene())
    (snapshot,) = snapshots(events)
    assert snapshot.payload["failed"] == "unavailable"
    assert due == 0


def test_only_the_first_snapshot_is_read_and_an_empty_one_adds_nothing() -> None:
    async def scene() -> tuple[Event, ...]:
        return await one_run(await loop_with(Recorder(answer()), FISH), "m1")

    events = asyncio.run(scene())
    (snapshot,) = snapshots(events)
    front = Front(tools=(), system=("A made-up prompt.",))
    text = snapshot.payload["text"]
    assert isinstance(text, str) and text
    assert session_front(front, events) == Front((), ("A made-up prompt.", text))
    second = dataclasses.replace(
        snapshot, seq=99, payload={**snapshot.payload, "text": "x"}
    )
    assert session_front(front, (*events, second)).system[-1] == text
    empty = dataclasses.replace(snapshot, payload={**snapshot.payload, "text": ""})
    assert session_front(front, (empty,)) == front
    assert session_front(front, ()) == front


def test_a_rebuilt_request_holds_the_index_its_run_was_sent() -> None:
    recorder = Recorder(answer())

    async def scene() -> tuple[Event, ...]:
        loop = await loop_with(recorder, FISH, LETTER)
        await one_run(loop, "m1")
        # A private run after it, whose index lists a fact it was not sent.
        await loop.inbox.accept(inbound("m2", "Hello."))
        await run_turn(SESSION, dataclasses.replace(ON, private=True), loop.deps)
        return await loop.events(SESSION)

    events = asyncio.run(scene())
    sent = recorder.requests[0]
    run_id = next(event.run_id for event in events if event.type == "run_started")
    assert run_id is not None
    rebuild = Rebuild(
        system_texts=SPEC.system_texts,
        tools=sent.tools,
        max_output=sent.max_output,
        deadline_ms=sent.deadline_ms,
        retries=sent.retries,
    )
    run = run_requests(events, run_id, rebuild, "chat")
    assert not isinstance(run, Failure), run
    # All but the name of the model that answered: the set is sent to others.
    *before, _, index = sent.system
    assert run.requests[0].request.system == (*before, index)


def test_a_trial_with_memory_on_starts_from_an_empty_memory_of_its_own(
    tmp_path: Path,
) -> None:
    # The settings name a store of yours that holds a fact the index would list.
    mine = tmp_path / "mine"
    (mine / "memory").mkdir(mode=0o700, parents=True)
    yours = FileMemoryStore(mine / "memory")
    assert not isinstance(asyncio.run(yours.put(item())), Failure)
    trial = Trial(tmp_path, quick_settings(dir=f'"{mine}"'))
    assert load_config(trial.settings).store.dir == str(mine)
    assert load_config(trial.settings).memory.enabled
    trial.run(playing(DONE))
    (snapshot,) = snapshots(saved_events(trial))
    assert snapshot.payload["text"] == ""
    assert (snapshot.payload["listed"], snapshot.payload["more"]) == ([], 0)
    kept = asyncio.run(yours.items())
    assert not isinstance(kept, Failure) and kept.items == (item(),)
    # The trial's own store is removed when it ends, so none of it is kept.
    store = trial.folder / "harness" / "store"
    assert (store / "state.db").is_file() and not (store / "memory").exists()


def test_a_snapshot_with_no_text_is_a_broken_log() -> None:
    async def scene() -> tuple[Event, ...]:
        return await one_run(await loop_with(Recorder(answer())), "m1")

    events = asyncio.run(scene())
    broken = tuple(
        dataclasses.replace(event, payload={**event.payload, "text": 5})
        if event.type == "memory_snapshot"
        else event
        for event in events
    )
    view = view_of(broken)
    assert isinstance(view, Failure) and view.kind == "fatal"
    whole = view_of(events)
    assert not isinstance(whole, Failure)
    assert whole.memory_indexes == {False}
