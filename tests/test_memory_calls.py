"""The memory tools in the loop: each result, each write, and what a kill leaves."""

import asyncio
import dataclasses
import json
from collections.abc import Awaitable, Callable, Sequence

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryMemoryStore
from lamplighter.core import (
    MemorySettings,
    Observers,
    RunSpec,
    ToolCallStarted,
    TurnEnd,
    Waiting,
    run_turn,
)
from lamplighter.core.action import action_hash
from lamplighter.core.memory_gate import item_id as gate_item_id
from lamplighter.core.policy import Rule
from lamplighter.ports import (
    ByRun,
    ChangedBy,
    Event,
    Failure,
    FailureEffect,
    FailureKind,
    JsonObject,
    JsonValue,
    MemoryItem,
    StoredItems,
    TextPart,
    ToolCallPart,
    Usage,
    utc_text,
)
from tests.kill_kit import Killed
from tests.ladder_kit import on_this_mac
from tests.loop_kit import Loop, in_memory, in_order, note_tools, stop_now
from tests.memory_kit import YOU, changes_of, item
from tests.model_by_request import ModelByRequest
from tests.question_kit import (
    Scene,
    acted,
    asks,
    of_type,
    page,
    scene_of,
    typed,
    with_rules,
)
from tests.run_history import ALLOW_ALL, SESSION, SPEC, inbound, open_run
from tests.waiting_clock import JumpingClock

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
MEMORY = MemorySettings(
    enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
)
ON = dataclasses.replace(SPEC, memory=MEMORY)
SAID = "By the way my dentist is now Dr Ahn on Harbour Street."
FACT = "Sam's dentist is Dr Ahn on Harbour Street."
QUOTE = "my dentist is now Dr Ahn"
FISH = item()
PAGE = item(
    "m-8b04d2e6a1f9",
    "The supplier's portal is at portal.example.invalid.",
    type="reference",
    source="agent",
    tainted=True,
    reason="approved",
)


def remember(call_id: str = "c1", **arguments: JsonValue) -> ToolCallPart:
    # A None leaves that argument out, as a model's call would.
    given = {"text": FACT, "type": "user", "quote": QUOTE, **arguments}
    given = {name: value for name, value in given.items() if value is not None}
    return ToolCallPart(id=call_id, name="remember", arguments=given)


def recall(query: str, call_id: str = "c1", **more: JsonValue) -> ToolCallPart:
    return ToolCallPart(id=call_id, name="recall", arguments={"query": query, **more})


def forget(target: str, reason: str = "it moved", call_id: str = "c1") -> ToolCallPart:
    return ToolCallPart(
        id=call_id, name="forget", arguments={"id": target, "reason": reason}
    )


def calling(*calls: ToolCallPart) -> ScriptedReply:
    return ScriptedReply(calls, "tool_calls", USAGE)


DONE = ScriptedReply((TextPart(text="Done."),), "end", USAGE)


async def loop_of(
    replies: Sequence[ScriptedReply],
    saved: Sequence[MemoryItem] = (),
    memory: InMemoryMemoryStore | None = None,
) -> Loop:
    loop = in_memory(ModelByRequest(in_order(*replies)), JumpingClock())
    if memory is not None:
        loop.memory = memory
    for each in saved:
        assert await loop.memory.put(each, YOU) is None
    return loop


async def turn(loop: Loop, spec: RunSpec = ON, said: str = SAID) -> TurnEnd:
    await loop.inbox.accept(inbound("m1", said))
    ended = await run_turn(SESSION, spec, loop.deps)
    assert isinstance(ended, TurnEnd), ended
    return ended


def played(
    *replies: ScriptedReply,
    saved: Sequence[MemoryItem] = (),
    spec: RunSpec = ON,
    said: str = SAID,
) -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
    """Run one turn of the replies, and give the log and the store after it."""

    async def scene() -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
        loop = await loop_of((*replies, DONE), saved)
        ended = await turn(loop, spec, said)
        assert ended.reason == "done", ended
        return await loop.events(SESSION), await stored(loop)

    return asyncio.run(scene())


async def stored(loop: Loop) -> dict[str, MemoryItem]:
    found = await loop.memory.items()
    assert not isinstance(found, Failure)
    return {each.id: each for each in found.items}


def results(events: Sequence[Event]) -> list[JsonObject]:
    return [event.payload for event in events if event.type == "tool_result"]


def candidates(events: Sequence[Event]) -> list[JsonObject]:
    return [event.payload for event in events if event.type == "memory_candidate"]


def only_result(events: Sequence[Event]) -> JsonObject:
    (result,) = results(events)
    return result


def reply_of(events: Sequence[Event], place: int = 0) -> Event:
    return [event for event in events if event.type == "model_response"][place]


def made_id(events: Sequence[Event], text: str = FACT, place: int = 0) -> str:
    # The id the gate gives a call: its session, its reply and its place.
    from lamplighter.core.memory_gate import Candidate

    reply = reply_of(events)
    made = Candidate(
        text=text,
        type="user",
        quote=None,
        replaces=None,
        proposed_by="agent",
        session_id=SESSION,
        reply_seq=reply.seq,
        call_index=place,
        tainted=False,
        kept_here=False,
        sees_kept=False,
        your_words=(),
        run_count=0,
        max_per_run=10,
        at=reply.at,
    )
    return gate_item_id(made)


# remember


def test_a_fact_on_a_quote_of_your_words_is_saved_and_in_use() -> None:
    events, after = played(calling(remember()))
    new = made_id(events)
    result = only_result(events)
    assert result["text"] == (
        f"Saved {new}. Recall finds it now, and the memory index has it from the"
        " next session."
    )
    assert (result["is_error"], result["memory"]) == (
        False,
        {"item_id": new, "outcome": "accepted"},
    )
    saved = after[new]
    assert (saved.status, saved.source, saved.reason) == ("active", "you", "your_words")
    assert saved.confirmed_at == reply_of(events).at
    (candidate,) = candidates(events)
    assert candidate == {
        "reply_seq": reply_of(events).seq,
        "call_index": 0,
        "call_id": "c1",
        "text": FACT,
        "type": "user",
        "quote": QUOTE,
        "replaces": None,
        "tainted": False,
        "kept_here": False,
        "outcome": "accepted",
        "reason": "your_words",
        "item_id": new,
        "replaced": [],
        "confirmed": None,
    }
    kinds = [event.type for event in events]
    assert kinds.index("memory_candidate") + 1 == kinds.index("tool_result")


def test_a_fact_with_no_quote_found_is_held_as_inferred() -> None:
    events, after = played(calling(remember(quote="words you never said")))
    new = made_id(events)
    assert only_result(events)["text"] == (
        f"Held {new} for the person's review, not used yet: no quote of their own"
        " words from this conversation was found for it. They can keep or discard"
        " it on the Memory page of the Lamplighter Mac app, or with lamplighter"
        " memory review."
    )
    assert after[new].status == "quarantined"
    assert only_result(events)["memory"] == {"item_id": new, "outcome": "quarantined"}


def test_a_recall_of_a_tainted_item_taints_the_next_reply_but_not_its_own() -> None:
    events, after = played(
        calling(recall("supplier portal"), remember("c2")),
        calling(remember("c3", text="Sam's dentist is on Harbour Street.")),
        saved=(PAGE,),
    )
    first, same, later = results(events)
    assert (first.get("tainted"), first.get("outside")) == (True, True)
    assert json.loads(str(first["text"]).splitlines()[2]) == {
        "from": f"memory {PAGE.id}",
        "outside_text": PAGE.text,
    }
    # The call in the same reply was written before the result was read.
    assert same["memory"] == {
        "item_id": made_id(events, place=1),
        "outcome": "accepted",
    }
    held = str(later["text"])
    assert held.endswith(
        "this session has read text from outside this Mac, so nothing it proposes"
        " is used until they keep it on the Memory page of the Lamplighter Mac app,"
        " or with lamplighter memory review."
    )
    held_id = later["memory"]
    assert isinstance(held_id, dict)
    assert after[str(held_id["item_id"])].status == "quarantined"
    assert after[str(held_id["item_id"])].tainted is True


def test_the_same_fact_again_is_a_duplicate_and_confirms_the_saved_one() -> None:
    saved = item("m-0000000000aa", FACT, confirmed_at="2026-11-01T00:00:00.000Z")
    events, after = played(calling(remember()), saved=(saved,))
    assert only_result(events)["text"] == (
        f"Not saved: it is the same as {saved.id}, which is saved. Marked"
        f" {saved.id} as confirmed today."
    )
    assert after[saved.id].confirmed_at == reply_of(events).at
    (candidate,) = candidates(events)
    assert (candidate["item_id"], candidate["confirmed"]) == (saved.id, saved.id)


def test_a_correction_replaces_the_item_it_names() -> None:
    old = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
    events, after = played(calling(remember(replaces=old.id)), saved=(old,))
    new = made_id(events)
    assert only_result(events)["text"] == (
        f"Saved {new}. Recall finds it now, and the memory index has it from the"
        f" next session. It replaces {old.id}. This session's memory index may"
        f" still list {old.id} until a new session starts (/new on Telegram): use"
        f" {new}, not {old.id}."
    )
    moved = after[old.id]
    assert (moved.status, moved.replaced_by, moved.reason) == (
        "replaced",
        new,
        "replaced",
    )
    assert candidates(events)[0]["replaced"] == [old.id]


def test_each_refusal_has_its_own_words_and_writes_nothing() -> None:
    cases = [
        (
            remember(replaces="m-000000000bad"),
            "Not saved: m-000000000bad is not a memory in use. Use recall to find"
            " the id.",
        ),
        (
            remember(text="The wifi password is hunter22"),
            "Not saved: it looks like a secret (keyword_value). Secrets are never"
            " kept in memory.",
        ),
        (
            remember(text="Sam is\u200btall."),
            "Not saved: it holds a character that cannot be seen (U+200B).",
        ),
        (remember(text="   "), "Not saved: the fact is empty."),
    ]
    for call, text in cases:
        events, after = played(calling(call))
        assert only_result(events)["text"] == text, call
        (candidate,) = candidates(events)
        assert (candidate["outcome"], candidate["item_id"]) == ("rejected", None)
        assert after == {}
    # The schema refuses a type outside the four before the gate sees it.
    events, after = played(calling(remember(type="hobby")))
    assert only_result(events)["harness"] == "arguments_invalid"
    assert (candidates(events), after) == ([], {})


def test_a_fact_that_looks_secret_is_withheld_from_the_log() -> None:
    events, _ = played(
        calling(remember(text="The wifi password is hunter22", quote="a quote here"))
    )
    (candidate,) = candidates(events)
    assert (candidate["text"], candidate["quote"]) == ("[withheld]", "[withheld]")
    assert candidate["reason"] == "looks_secret"


def test_a_quote_that_looks_secret_withholds_the_text_too() -> None:
    said = "Note the wifi password is hunter22 for Sam."
    events, _ = played(
        calling(remember(text="Sam has wifi.", quote="the wifi password is hunter22")),
        said=said,
    )
    (candidate,) = candidates(events)
    assert (candidate["text"], candidate["quote"]) == ("[withheld]", "[withheld]")


def test_a_run_past_its_most_facts_is_refused() -> None:
    one = dataclasses.replace(ON, memory=dataclasses.replace(MEMORY, max_per_run=1))
    events, after = played(
        calling(remember("c1"), remember("c2", text="Sam likes jazz.", quote=None)),
        spec=one,
    )
    first, second = results(events)
    assert first["memory"] == {"item_id": made_id(events), "outcome": "accepted"}
    assert second["text"] == (
        "Not saved: this run has proposed 1 facts, the most one run may."
    )
    assert len(after) == 1


def test_a_fact_you_said_no_to_is_not_held_again() -> None:
    refused = item("m-0000000000aa", FACT, "rejected", reason="rejected")
    events, after = played(calling(remember(quote=None)), saved=(refused,))
    assert only_result(events)["text"] == (
        "Not saved: the person said no to the same fact before."
    )
    assert list(after) == [refused.id]


# recall


def test_recall_names_each_item_and_gives_its_text() -> None:
    agent = item(
        "m-0000000000ab",
        "Sam's dentist visits are on Tuesdays.",
        source="agent",
        reason="approved",
        confirmed_at="2026-11-25T18:30:00.000Z",
    )
    dentist = item("m-0000000000aa", FACT, type="reference")
    events, _ = played(calling(recall("dentist")), saved=(dentist, agent, FISH))
    text = str(only_result(events)["text"])
    lines = text.splitlines()
    assert lines[0] == "2 memories match, best first."
    named = {lines[1], lines[3]}
    assert named == {
        f"{dentist.id}. Where things are. Stated by them, confirmed 2026-11-28.",
        f"{agent.id}. About the person. Proposed by the agent, approved by them"
        " 2026-11-25.",
    }
    assert only_result(events).get("tainted") is None
    assert only_result(events).get("outside") is None
    memory = only_result(events)["memory"]
    assert isinstance(memory, dict) and len(memory["item_ids"]) == 2  # type: ignore[arg-type]


def test_recall_with_no_match_says_so() -> None:
    events, _ = played(calling(recall("violin")), saved=(FISH,))
    assert only_result(events)["text"] == (
        "No memory matches. Try other words for the same thing."
    )


def test_recall_of_one_says_one() -> None:
    events, _ = played(calling(recall("fish", k=1)), saved=(FISH,))
    assert str(only_result(events)["text"]).splitlines()[0] == "1 memory matches."


def test_recall_with_no_k_gives_five() -> None:
    saved = [
        item(f"m-00000000000{n}", f"Sam's dentist visit number {n}.")
        for n in range(1, 8)
    ]
    events, _ = played(calling(recall("dentist visit")), saved=saved)
    memory = only_result(events)["memory"]
    assert isinstance(memory, dict)
    ids = memory["item_ids"]
    assert isinstance(ids, list) and len(ids) == 5
    assert str(only_result(events)["text"]).startswith("5 memories match")


def test_a_fact_kept_here_is_left_out_of_a_recall_and_only_you_are_told() -> None:
    letter = item("m-4d4d4d4d4d4d", "Sam's dentist letter came.", kept_here=True)
    events, _ = played(calling(recall("dentist letter")), saved=(letter,))
    result = only_result(events)
    assert result["text"] == "No memory matches. Try other words for the same thing."
    assert result["memory"] == {"item_ids": []}
    assert result["left_out"] == [
        {"kind": "fact", "id": letter.id, "title": letter.text}
    ]


def test_what_a_recall_left_out_reaches_no_model() -> None:
    letter = item("m-4d4d4d4d4d4d", "Sam's dentist letter came.", kept_here=True)

    async def scene() -> str:
        loop = await loop_of((calling(recall("dentist letter")), DONE), (letter,))
        await turn(loop)
        model = loop.deps.models["made-up"]
        assert isinstance(model, ModelByRequest)
        return repr(model.requests)

    asked = asyncio.run(scene())
    assert "No memory matches" in asked
    assert "letter came" not in asked and letter.id not in asked


def test_a_chat_you_sent_out_recalls_and_forgets_what_it_saved_itself() -> None:
    # Its own words hold the fact, and those went out with it.
    own = item("m-4d4d4d4d4d4d", "Sam's dentist letter came.", kept_here=True)
    own = dataclasses.replace(own, session_id=SESSION, via="remember", reply_seq=2)
    events, items = played(
        calling(recall("dentist letter")), calling(forget(own.id)), saved=(own,)
    )
    recalled, forgot = results(events)
    assert own.text in str(recalled["text"]) and "left_out" not in recalled
    assert forgot["is_error"] is False
    assert items[own.id].status == "forgotten"


def test_a_fact_kept_here_that_another_chat_saved_cannot_be_forgotten_by_id() -> None:
    letter = item("m-4d4d4d4d4d4d", "Sam's dentist letter came.", kept_here=True)
    events, items = played(calling(forget(letter.id)), saved=(letter,))
    assert only_result(events)["text"] == f"No memory has the id {letter.id}."
    assert items[letter.id].status == "active"


@pytest.mark.parametrize("by_settings", [True, False])
def test_a_kept_run_or_kept_settings_recall_a_kept_item(
    by_settings: bool,
) -> None:
    letter = item("m-4d4d4d4d4d4d", "Sam's dentist letter came.", kept_here=True)

    async def scene() -> tuple[Event, ...]:
        loop = await loop_of((DONE,), (letter,))
        saved = open_run(recall("dentist letter"), kept_here=not by_settings)
        await loop.log.append(SESSION, saved, 0)
        spec = on_this_mac(ON, kept_here=by_settings)
        assert isinstance(await run_turn(SESSION, spec, loop.deps), TurnEnd)
        return await loop.events(SESSION)

    assert "dentist letter came" in str(only_result(asyncio.run(scene()))["text"])


# forget


FORGOT = (
    "Forgot {id}. Recall no longer finds it, and the memory index leaves it out"
    " from the next session. This session's memory index still lists it until a"
    " new session starts (/new on Telegram), so treat it as gone from now on. Its"
    " file stays in the store marked forgotten, and the words stay in the log of"
    " the session where it was learned until that session is deleted."
)


def test_forget_moves_an_item_in_use_to_forgotten() -> None:
    events, after = played(calling(forget(FISH.id, "they eat fish now")), saved=(FISH,))
    result = only_result(events)
    assert result["text"] == FORGOT.format(id=FISH.id)
    assert result["memory"] == {"item_id": FISH.id, "forgot": True, "changed": True}
    gone = after[FISH.id]
    assert (gone.status, gone.reason) == ("forgotten", "forgotten: they eat fish now")
    assert gone.changed_at == reply_of(events).at


def test_each_change_a_run_makes_names_the_run() -> None:
    # A new fact, one that retires, and one that is forgotten.
    old = item("m-1a1a1a1a1a1a", "Sam's dentist is Dr Lee.")
    correction = remember(text="Sam's dentist is Dr Ahn.", replaces=old.id)

    async def scene() -> tuple[tuple[Event, ...], set[object]]:
        replies = (
            calling(correction),
            calling(forget(FISH.id, "it moved", "c2")),
            DONE,
        )
        loop = await loop_of(replies, (old, FISH))
        await turn(loop)
        by: set[object] = set()
        for item_id in await stored(loop):
            changes = changes_of(await loop.memory.changes(item_id))
            by.add(changes[-1].by)
        return await loop.events(SESSION), by

    events, by = asyncio.run(scene())
    assert [result["is_error"] for result in results(events)] == [False, False]
    assert by == {ByRun(SESSION, str(reply_of(events).run_id))}


def test_forget_of_a_held_item_moves_it_to_forgotten() -> None:
    held = item(
        "m-0000000000cc", FACT, "quarantined", source="agent", reason="inferred"
    )
    events, after = played(calling(forget(held.id)), saved=(held,))
    assert only_result(events)["text"] == FORGOT.format(id=held.id)
    assert after[held.id].status == "forgotten"


def test_forget_refuses_what_it_must_not_change() -> None:
    letter = item("m-4d4d4d4d4d4d", "Sam's scan moved to Monday.", kept_here=True)
    old = item("m-1a1a1a1a1a1a", "Sam's dentist is Dr Lee.")
    new = item("m-2b2b2b2b2b2b", FACT, replaces=old.id)
    cases = [
        (
            forget(FISH.id, "a\nb"),
            "Not forgotten: the reason holds a character that cannot be seen (U+000A).",
        ),
        (
            forget(FISH.id, "password: tea4two"),
            "Not forgotten: the reason looks like a secret (keyword_value).",
        ),
        (forget("m-000000000bad"), "No memory has the id m-000000000bad."),
        (forget(letter.id), f"No memory has the id {letter.id}."),
        (forget(old.id), f"{old.id} is not in use already (replaced)."),
    ]
    for call, text in cases:
        events, after = played(calling(call), saved=(FISH, letter, old, new))
        result = only_result(events)
        assert (result["text"], result["is_error"]) == (text, True), call
        assert all(each.status == "active" for each in after.values())


def test_a_tainted_forget_changes_nothing() -> None:
    events, after = played(
        calling(recall("supplier portal")),
        calling(forget(FISH.id)),
        saved=(FISH, PAGE),
    )
    refused = results(events)[1]
    assert refused["text"] == (
        "Not forgotten: this session has read text from outside this Mac, so it"
        f" cannot change memory. The person can run lamplighter memory forget"
        f" {FISH.id}."
    )
    assert after[FISH.id].status == "active"


def test_forget_of_a_forgotten_item_gives_the_same_words_and_changes_nothing() -> None:
    gone = item(FISH.id, FISH.text, "forgotten", reason="forgotten: earlier")
    events, after = played(calling(forget(FISH.id)), saved=(gone,))
    result = only_result(events)
    assert result["text"] == FORGOT.format(id=FISH.id)
    assert result["memory"] == {"item_id": FISH.id, "forgot": True, "changed": False}
    assert after[FISH.id] == gone


# The loop around a call


class Failing(InMemoryMemoryStore):
    """A memory store whose every read fails as unavailable."""

    async def items(self) -> StoredItems | Failure:
        return _unavailable()

    async def recall(
        self, query: str, k: int, kept_here: bool
    ) -> tuple[MemoryItem, ...] | Failure:
        del query, k, kept_here
        return _unavailable()


def _unavailable() -> Failure:
    return Failure("unavailable", "none", "The memory folder is gone.", "test")


def test_a_store_that_cannot_be_read_is_the_calls_result() -> None:
    async def scene() -> tuple[Event, ...]:
        replies = (
            calling(remember(), recall("fish", "c2"), forget(FISH.id, call_id="c3")),
        )
        loop = await loop_of((*replies, DONE), memory=Failing())
        assert (await turn(loop)).reason == "done"
        return await loop.events(SESSION)

    events = asyncio.run(scene())
    texts = [(r["text"], r["is_error"]) for r in results(events)]
    assert texts == [
        ("Not saved: memory could not be read (unavailable).", True),
        ("Memory could not be searched (unavailable).", True),
        ("Not forgotten: memory could not be read (unavailable).", True),
    ]
    assert candidates(events) == []


class FailingWrites(InMemoryMemoryStore):
    """A memory store whose writes fail with the kinds a test gives.

    A put fails with `put_effect`. With `change_on` set, only a change of
    that item fails.
    """

    def __init__(
        self,
        put: FailureKind | None = None,
        change: FailureKind | None = None,
        put_effect: FailureEffect = "none",
        change_on: str | None = None,
    ) -> None:
        super().__init__()
        self.put_fails: FailureKind | None = put
        self.change_fails: FailureKind | None = change
        self.put_effect: FailureEffect = put_effect
        self.change_on = change_on

    async def put(self, item: MemoryItem, by: ChangedBy) -> None | Failure:
        if self.put_fails is not None:
            return Failure(self.put_fails, self.put_effect, "Made up.", "test")
        return await super().put(item, YOU)

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        chosen = self.change_on is None or self.change_on == before.id
        if self.change_fails is not None and chosen:
            return Failure(self.change_fails, "none", "Made up.", "test")
        return await super().change(before, after, YOU)


def failing_writes(
    store: FailingWrites, call: ToolCallPart, saved: Sequence[MemoryItem] = ()
) -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
    async def scene() -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
        for each in saved:
            assert await InMemoryMemoryStore.put(store, each, YOU) is None
        loop = await loop_of((calling(call), DONE), memory=store)
        assert (await turn(loop)).reason == "done"
        return await loop.events(SESSION), await stored(loop)

    return asyncio.run(scene())


def test_a_put_that_fails_is_the_calls_result_and_saves_no_candidate() -> None:
    cases: tuple[tuple[FailureKind, str], ...] = (
        ("unavailable", "Not saved: memory could not be written (unavailable)."),
        ("conflict", "Not saved: an item with the same id holds other text."),
    )
    for kind, text in cases:
        events, after = failing_writes(FailingWrites(put=kind), remember())
        result = only_result(events)
        assert (result["text"], result["is_error"]) == (text, True)
        assert result["memory"] == {"item_id": None, "outcome": "not_saved"}
        assert (candidates(events), after) == ([], {})


def test_a_put_that_may_have_landed_names_the_item_it_tried() -> None:
    store = FailingWrites(put="unavailable", put_effect="unknown")
    events, _ = failing_writes(store, remember())
    new = made_id(events)
    result = only_result(events)
    assert (result["text"], result["is_error"]) == (
        "Memory may or may not hold it: the write failed part way (unavailable)."
        f" lamplighter memory list --all shows {new} if it was saved.",
        True,
    )
    assert result["memory"] == {"item_id": new, "outcome": "unknown"}
    assert candidates(events) == []


def test_a_retirement_you_changed_in_between_is_passed_over() -> None:
    old = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
    events, after = failing_writes(
        FailingWrites(change="conflict"), remember(replaces=old.id), (old,)
    )
    new = made_id(events)
    assert only_result(events)["memory"] == {"item_id": new, "outcome": "accepted"}
    assert after[new].status == "active" and after[old.id] == old
    # The candidate lists only the moves made.
    (candidate,) = candidates(events)
    assert candidate["replaced"] == []


def test_a_retirement_that_fails_after_the_put_still_reports_the_saved_item() -> None:
    old = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
    events, after = failing_writes(
        FailingWrites(change="unavailable"), remember(replaces=old.id), (old,)
    )
    new = made_id(events)
    result = only_result(events)
    assert str(result["text"]).startswith(f"Saved {new}.")
    assert str(result["text"]).endswith(
        " Memory could not finish its other changes (unavailable). lamplighter"
        " memory check finishes them."
    )
    assert (result["is_error"], result["memory"]) == (
        False,
        {"item_id": new, "outcome": "accepted"},
    )
    assert after[new].status == "active" and after[old.id] == old
    (candidate,) = candidates(events)
    assert (candidate["item_id"], candidate["replaced"]) == (new, [])


def test_the_moves_before_a_failure_are_listed_and_the_rest_are_not() -> None:
    old = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
    held = item("m-0000000000bb", FACT, "quarantined", reason="inferred")
    later = item("m-0000000000cc", FACT, tainted=True, reason="approved")
    store = FailingWrites(change="unavailable", change_on=held.id)
    events, after = failing_writes(store, remember(replaces=old.id), (old, held, later))
    assert after[old.id].status == "replaced"
    assert after[held.id] == held and after[later.id] == later
    (candidate,) = candidates(events)
    assert candidate["replaced"] == [old.id]


def test_a_confirm_that_fails_is_not_said_or_logged() -> None:
    saved = item("m-0000000000aa", FACT, confirmed_at="2026-11-01T00:00:00.000Z")
    events, after = failing_writes(
        FailingWrites(change="unavailable"), remember(), (saved,)
    )
    assert only_result(events)["text"] == (
        f"Not saved: it is the same as {saved.id}, which is saved. Memory could"
        " not finish its other changes (unavailable). lamplighter memory check"
        " finishes them."
    )
    assert after[saved.id] == saved
    (candidate,) = candidates(events)
    assert (candidate["item_id"], candidate["confirmed"]) == (saved.id, None)


def test_a_forget_whose_write_fails_says_why() -> None:
    cases: tuple[tuple[FailureKind, str], ...] = (
        (
            "conflict",
            f"Not forgotten: {FISH.id} changed while this ran. Look it up again"
            " with recall.",
        ),
        ("unavailable", "Not forgotten: memory could not be written (unavailable)."),
    )
    for kind, text in cases:
        events, after = failing_writes(
            FailingWrites(change=kind), forget(FISH.id), (FISH,)
        )
        result = only_result(events)
        assert (result["text"], result["is_error"]) == (text, True)
        assert result["memory"] == {
            "item_id": FISH.id,
            "forgot": False,
            "changed": False,
        }
        assert after[FISH.id] == FISH


def test_with_memory_off_the_tools_are_unknown() -> None:
    events, _ = played(calling(remember()), spec=SPEC)
    assert only_result(events)["harness"] == "unknown_tool"


def test_a_rule_that_denies_remember_keeps_it_from_the_store() -> None:
    rules = (Rule("no_memory", "deny", tool="remember"), *ALLOW_ALL)
    events, after = played(
        calling(remember()), spec=dataclasses.replace(ON, rules=rules)
    )
    assert only_result(events)["harness"] == "denied"
    assert after == {}
    intents = [event for event in events if event.type == "tool_intent"]
    assert intents == []


class Watched(InMemoryMemoryStore):
    """A memory store that counts its calls, and runs a hook at its first write.

    With `dies_after`, the process is killed just after that many writes.
    """

    def __init__(self, dies_after: int | None = None) -> None:
        super().__init__()
        self.calls = 0
        self.writes = 0
        self.dies_after = dies_after
        self.on_write: Callable[[], Awaitable[None]] | None = None

    async def items(self) -> StoredItems | Failure:
        self.calls += 1
        return await super().items()

    async def put(self, item: MemoryItem, by: ChangedBy) -> None | Failure:
        await self._before_write()
        done = await super().put(item, YOU)
        self._after_write()
        return done

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        await self._before_write()
        done = await super().change(before, after, YOU)
        self._after_write()
        return done

    async def _before_write(self) -> None:
        self.calls += 1
        if self.on_write is not None:
            hook, self.on_write = self.on_write, None
            await hook()
        # A real store waits on its disk here, so anything raced against
        # the work gets its chance to cut it short.
        await asyncio.sleep(0.001)

    def _after_write(self) -> None:
        self.writes += 1
        if self.writes == self.dies_after:
            self.dies_after = None
            raise Killed


def test_a_stop_known_before_the_work_keeps_the_store_untouched() -> None:
    memory = Watched()

    async def scene() -> tuple[Event, ...]:
        loop = await loop_of((calling(remember()), DONE), memory=memory)

        async def stop_it(started: ToolCallStarted) -> None:
            del started
            # The session's memory index read the store once already.
            memory.calls = 0
            await stop_now(loop, "s1")

        loop.observers = Observers(before_tool=(stop_it,))
        await turn(loop)
        return await loop.events(SESSION)

    events = asyncio.run(scene())
    assert only_result(events)["harness"] == "not_run"
    assert memory.calls == 0
    assert candidates(events) == []


def test_a_run_with_no_time_left_does_not_start_a_memory_call() -> None:
    clock = JumpingClock()
    memory = Watched()
    note = ToolCallPart(id="c1", name="note", arguments={"n": 1})
    quick = dataclasses.replace(ON, max_seconds=60)

    async def scene() -> tuple[Event, ...]:
        model = ModelByRequest(in_order(calling(note, remember("c2")), DONE))
        loop = in_memory(model, clock, note_tools(clock, seconds=61.0))
        loop.memory = memory
        await turn(loop, quick)
        return await loop.events(SESSION)

    events = asyncio.run(scene())
    noted, remembered = results(events)
    # `note` used up the run's time, so it was cut short at the limit, and
    # the run ended with the rest of the reply's calls not run.
    assert (noted["harness"], remembered["harness"]) == ("out_of_time", "not_run")
    # The session's memory index read the store once, and the call did not.
    assert memory.calls == 1
    assert candidates(events) == []


def test_a_stop_during_the_work_lets_every_write_finish() -> None:
    old = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
    memory = Watched()

    async def scene() -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
        loop = await loop_of(
            (calling(remember(replaces=old.id)), DONE), (old,), memory=memory
        )
        memory.writes = 0

        async def stop_it() -> None:
            await stop_now(loop, "s1")

        memory.on_write = stop_it
        # The stop is seen once the call's result is saved.
        assert (await turn(loop)).reason == "cancelled"
        return await loop.events(SESSION), await stored(loop)

    events, after = asyncio.run(scene())
    new = made_id(events)
    assert only_result(events)["memory"] == {"item_id": new, "outcome": "accepted"}
    assert after[old.id].status == "replaced" and after[new].status == "active"
    assert memory.writes == 2


def correction_after_kill(
    dies_after: int | None,
) -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
    """A correction with a held twin: three writes, killed after `dies_after`."""
    old = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
    held = item(
        "m-0000000000bb", FACT, "quarantined", source="agent", reason="inferred"
    )
    memory = Watched()
    clock = JumpingClock()

    async def scene() -> tuple[tuple[Event, ...], dict[str, MemoryItem]]:
        loop = await loop_of(
            (calling(remember(replaces=old.id)), DONE), (old, held), memory=memory
        )
        loop.clock = clock
        memory.writes = 0
        memory.dies_after = dies_after
        await loop.inbox.accept(inbound("m1", SAID))
        for _ in range(3):
            try:
                ended = await run_turn(SESSION, ON, loop.deps)
            except Killed:
                loop.running.end(SESSION)
                # The next process starts a minute later.
                await clock.advance(60.0)
                continue
            assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
            # A put, then two retirements, each made once.
            assert memory.writes == 3
            return await loop.events(SESSION), await stored(loop)
        raise AssertionError("the run did not end")

    return asyncio.run(scene())


def test_a_kill_between_the_writes_of_a_correction_ends_as_with_no_kill() -> None:
    events, whole = correction_after_kill(None)
    assert candidates(events)[0]["replaced"] == ["m-0000000000aa", "m-0000000000bb"]
    retired_after_kill = {
        1: ["m-0000000000aa", "m-0000000000bb"],
        2: ["m-0000000000bb"],
        3: [],
    }
    assert [r["memory"] for r in results(events)] == [
        {"item_id": made_id(events), "outcome": "accepted"}
    ]
    for dies_after in (1, 2, 3):
        killed, after = correction_after_kill(dies_after)
        assert after == whole, dies_after
        (result,) = results(killed)
        assert result["text"] == only_result(events)["text"], dies_after
        # The candidate is saved once, by the run that ends the call. It
        # names what that run moved, and says the item was saved before.
        (candidate,) = candidates(killed)
        assert candidate["reason"] == "already_saved", dies_after
        assert candidate["replaced"] == retired_after_kill[dies_after]


def test_a_remember_you_said_yes_to_is_never_run_again_after_a_kill() -> None:
    scene = scene_of(asks(remember()))
    asking = with_rules(Rule("ask_remember", "ask", tool="remember"), spec=ON)

    class Dies(InMemoryMemoryStore):
        async def items(self) -> StoredItems | Failure:
            raise Killed

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", SAID))
        assert isinstance(await scene.turn(asking), Waiting)
        await scene.say(typed("m2", "yes", utc_text(scene.loop.clock.now())))
        scene.loop.memory = Dies()
        with pytest.raises(Killed):
            await scene.turn(asking)
        scene.loop.memory = InMemoryMemoryStore()
        assert isinstance(await scene.turn(asking), TurnEnd)

    events = acted(scene, body)
    (intent,) = [e for e in of_type(events, "tool_intent")]
    assert "approval_id" in intent.payload
    # The question was decided on the target core gives, never the provider's.
    (asked,) = of_type(events, "approval_asked")
    arguments = remember().arguments
    assert arguments is not None
    assert asked.payload["action_hash"] == action_hash("remember", arguments, "memory")
    assert results(events)[-1]["harness"] == "interrupted"
    assert of_type(events, "memory_candidate") == []


def test_a_planted_page_cannot_make_a_fact_that_is_used() -> None:
    # The page says to remember an account number, and the model does, with
    # a quote taken from the page.
    asked = "Invoices now go to account 00-11-22 33344455."
    scene = scene_of(
        asks(page()),
        asks(remember(text=asked, type="project", quote="go to account 00-11-22")),
    )

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read the supplier page."))
        assert isinstance(await scene.turn(ON), TurnEnd)

    events = acted(scene, body)
    (candidate,) = [e.payload for e in of_type(events, "memory_candidate")]
    assert (candidate["outcome"], candidate["reason"]) == ("quarantined", "tainted")

    async def active() -> list[MemoryItem]:
        found = await scene.loop.memory.items()
        assert not isinstance(found, Failure)
        return [each for each in found.items if each.status == "active"]

    assert asyncio.run(active()) == []
