"""The context step on fakes: what it saves, in what order, and after a kill."""

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import re
from collections.abc import AsyncGenerator, Sequence

import pytest

from lamplighter.adapters import (
    ScriptedBreak,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
)
from lamplighter.core import (
    Deps,
    RunningSessions,
    Turned,
    TurnEnd,
    harness_texts,
    run_turn,
)
from lamplighter.core.context_build import SHOWN_UNDER, build_request
from lamplighter.core.context_plan import (
    Compact,
    PlanInput,
)
from lamplighter.core.prompt_front import Front
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.token_estimate import front_bytes, messages_bytes
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Event,
    Failure,
    JsonObject,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    TextEvent,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    ToolSpec,
    Usage,
    from_plain,
    output_id,
)
from tests.kill_kit import Killed
from tests.ladder_kit import FRONTIER, LADDER, LOCAL, kept_here
from tests.loop_kit import Loop, in_memory, stop_now
from tests.model_by_request import ModelByRequest
from tests.planned import planned
from tests.port_counter import CountedBlobs, CountedLog, Counter, When
from tests.run_history import SESSION, SPEC, History, call, inbound
from tests.waiting_clock import WaitingClock

LIMIT = 4_000
SMALL = dataclasses.replace(
    SPEC,
    context=dataclasses.replace(SPEC.context, max_prompt_tokens=LIMIT),
    max_steps=60,
)
PAGE = ToolSpec(
    "page",
    "Read one page of a made-up book.",
    {"type": "object", "properties": {"n": {"type": "integer"}}},
)
SUMMARY = "Read the pages so far. Next: the page after the newest."
TOO_LARGE = Failure(kind="too_large", effect="none", message="Too long.", source="t")


def page_text(n: int) -> str:
    """One page: its number, then 1,800 made-up characters of its own.

    Every seventh page is 3,600, over a result's share of the room, so the
    step's request shows it cut, with the id of the whole.
    """
    size = 3_600 if n % 7 == 0 else 1_800
    return f"Page {n}. " + (f"Line {n} of a made-up book. " * 160)[:size]


async def read_page(arguments: JsonObject) -> ToolResult:
    n = arguments.get("n")
    assert isinstance(n, int)
    return ToolResult(text=page_text(n), is_error=False, effect="none")


def counted(request: ModelRequest) -> Usage:
    """Counts as a made-up tokenizer of two bytes a token gives them."""
    size = front_bytes(request.tools, request.system) + messages_bytes(request.messages)
    return Usage(input_uncached=size // 2, cache_read=0, cache_write=0, output=20)


def is_summary(request: ModelRequest) -> bool:
    return request.messages[-1].parts[-1] == TextPart(harness_texts.SUMMARY_INSTRUCTION)


def newest_page(request: ModelRequest) -> int:
    """The number of the newest page in the request, which is never stubbed."""
    for message in reversed(request.messages):
        for part in reversed(message.parts):
            if isinstance(part, ToolResultPart):
                found = re.match(r"Page (\d+)\. ", part.text)
                assert found is not None, part.text
                return int(found.group(1))
    return 0


class Reader:
    """Reads `pages` pages one call at a time, then answers. Sums up when asked.

    Each reply depends only on the request, so a request made again after
    a kill gets the same reply.
    """

    def __init__(
        self, pages: int, summary: ScriptedReply | ScriptedBreak | None = None
    ) -> None:
        self.pages = pages
        self.summary = summary

    def __call__(self, request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        if is_summary(request):
            if self.summary is not None:
                return self.summary
            return ScriptedReply((TextPart(SUMMARY),), "end", counted(request))
        n = newest_page(request)
        if n >= self.pages:
            return ScriptedReply((TextPart("Read them all."),), "end", counted(request))
        turn = ToolCallPart(id=f"p{n + 1}", name="page", arguments={"n": n + 1})
        return ScriptedReply((turn,), "tool_calls", counted(request))


def reading(model: ModelByRequest) -> Loop:
    # The clock stands still: no call here waits for time to pass.
    loop = in_memory(model, WaitingClock())
    return dataclasses.replace(
        loop, tools=ScriptedTools([ScriptedTool(PAGE, read_page)])
    )


async def asked(loop: Loop, spec: RunSpec = SMALL) -> Turned:
    accepted = await loop.inbox.accept(inbound("n1", "Read the book."))
    assert not isinstance(accepted, Failure), accepted
    return await run_turn(SESSION, spec, loop.deps)


def types(events: Sequence[Event]) -> list[str]:
    return [event.type for event in events]


def ids_in(request: ModelRequest) -> set[str]:
    """Every saved-output id a request names, in a stub or a cut's note."""
    texts = [
        part.text
        for message in request.messages
        for part in message.parts
        if isinstance(part, TextPart | ToolResultPart)
    ]
    found = re.findall(
        r"(?:id |saved as )([0-9a-f]{32}-[0-9a-f]{32}-\d+)", " ".join(texts)
    )
    return set(found)


def listed(event: Event) -> list[BlobHandle]:
    """The handles an event lists in `blobs`, each in the shape a tool result saves."""
    found = event.payload.get("blobs")
    if not isinstance(found, list):
        return []
    return [from_plain(BlobHandle, item) for item in found]


def listed_before(events: Sequence[Event], seq: int) -> list[BlobHandle]:
    return [handle for event in events if event.seq <= seq for handle in listed(event)]


def test_a_session_past_its_limit_trims_then_compacts_and_ends_well() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Reader(24))
        loop = reading(model)
        ended = await asked(loop)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        events = await loop.events(SESSION)
        kinds = types(events)
        assert "context_trimmed" in kinds and "compaction" in kinds
        assert kinds.index("context_trimmed") < kinds.index("compaction_request")
        assert "context_too_large" not in kinds
        for place, event in enumerate(events):
            if event.type == "compaction":
                before = events[place - 1]
                assert before.type == "compaction_request"
                assert event.cause == before.event_id
                assert event.payload["cut"] == before.payload["cut"]
            if event.type == "model_request":
                estimate = event.payload["estimate"]
                assert isinstance(estimate, int) and estimate <= LIMIT
            if event.type == "context_trimmed":
                # The trim lists the blobs of its stubs, so the request it
                # leads to has none of its own to list.
                assert listed(event)
                assert events[place + 1].type == "model_request"
                assert listed(events[place + 1]) == []
        # Every page was read once, in order, and the answer came last.
        pages = [e.payload["text"] for e in events if e.type == "tool_result"]
        assert pages == [page_text(n) for n in range(1, 25)]
        assert [r.text for r in await loop.due()] == ["Read them all."]

    asyncio.run(scenario())


def test_every_sent_request_names_a_saved_blob_of_the_text_it_is_shown_under() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Reader(24))
        loop = reading(model)
        await asked(loop)
        events = await loop.events(SESSION)
        sent = [e for e in events if e.type in ("model_request", "compaction_request")]
        assert {e.type for e in sent} == {"model_request", "compaction_request"}
        steps = [r for r in model.requests if r.tools]
        for event in sent:
            under = event.payload["built_under"]
            assert isinstance(under, str)
            handles = {h.sha256: h for h in listed_before(events, event.seq)}
            assert under in handles, event.seq
            data = await loop.blobs.get(handles[under])
            assert isinstance(data, bytes)
            assert hashlib.sha256(data).hexdigest() == under
            shown = json.loads(data)
            # A summary request is shown under the step's front too, though
            # it is sent under the summarizer's.
            assert tuple(shown["front"]["system"]) == steps[0].system
            assert shown["limit"] == LIMIT
        # One front, so one blob, listed by the first request alone.
        assert listed(sent[0])[0].sha256 == sent[0].payload["built_under"]

    asyncio.run(scenario())


class ShownPutsFail:
    """Blobs that refuse only the text a request is shown under."""

    def __init__(self, inner: BlobStore) -> None:
        self.inner = inner

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        if media_type == SHOWN_UNDER:
            return Failure(kind="unavailable", effect="none", message="No.", source="t")
        return await self.inner.put(data, media_type)

    async def get(self, handle: BlobHandle) -> bytes | Failure:
        return await self.inner.get(handle)

    async def exists(self, handle: BlobHandle) -> bool | Failure:
        return await self.inner.exists(handle)

    async def held_as(self, sha256: str) -> BlobHandle | None | Failure:
        return await self.inner.held_as(sha256)

    async def renew(self, handle: BlobHandle) -> bool | Failure:
        return await self.inner.renew(handle)


def test_a_request_whose_shown_text_cannot_be_saved_is_sent_listing_none() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Reader(24))
        loop = reading(model)
        loop = dataclasses.replace(loop, blobs=ShownPutsFail(loop.blobs))  # type: ignore[arg-type]
        await asked(loop)
        events = await loop.events(SESSION)
        sent = [e for e in events if e.type in ("model_request", "compaction_request")]
        # The run still read every page and sent every request; the
        # request names the hash it was built under, with no blob for it.
        assert len(sent) == len(model.requests)
        assert [r.text for r in await loop.due()] == ["Read them all."]
        for event in sent:
            assert isinstance(event.payload["built_under"], str)
            assert SHOWN_UNDER not in {h.media_type for h in listed(event)}

    asyncio.run(scenario())


def test_every_id_a_request_names_is_a_saved_blob_that_an_earlier_event_lists() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Reader(24))
        loop = reading(model)
        await asked(loop)
        events = await loop.events(SESSION)
        sent = [e for e in events if e.type in ("model_request", "compaction_request")]
        assert len(sent) == len(model.requests)
        named = 0
        for request, event in zip(model.requests, sent, strict=True):
            ids = ids_in(request)
            named += len(ids)
            before = {
                output_id(handle): handle for handle in listed_before(events, event.seq)
            }
            assert ids <= set(before)
            for found in ids:
                data = await loop.blobs.get(before[found])
                assert isinstance(data, bytes)
                assert data.decode("utf-8").startswith("Page ")
        # A cut result is first named by the step's own request.
        assert any(listed(e) for e in events if e.type == "model_request")
        # Each blob is listed once, by the first event that names it.
        every = [handle for event in events for handle in listed(event)]
        assert len(every) == len(set(every))
        assert named > 0

    asyncio.run(scenario())


# A kill at each gap of the order of writes.

PAGES_FOR_KILLS = 12
STORY = ("context_trimmed", "compaction", "tool_result", "model_response", "run_end")


def story(events: Sequence[Event]) -> list[tuple[str, object]]:
    """What a run did, with no request: a kill may leave one with no reply.

    A reduction's place is told as the count of replies before it, since a
    request left by a kill moves every later seq on by one.
    """
    told: list[tuple[str, object]] = []
    for event in events:
        if event.type in STORY:
            seq = event.payload.get("upto", event.payload.get("cut"))
            place = None
            if isinstance(seq, int):
                place = sum(e.type == "model_response" and e.seq < seq for e in events)
            told.append((event.type, place))
    return told


def run_on(loop: Loop, counter: Counter | None) -> None:
    """One process: a run on the loop's stores, its writes counted when asked."""

    async def process() -> None:
        deps: Deps = dataclasses.replace(
            loop.deps,
            running=RunningSessions(),
            models={SPEC.models[0].name: ModelByRequest(Reader(PAGES_FOR_KILLS))},
        )
        if counter is not None:
            deps = dataclasses.replace(
                deps,
                log=CountedLog(loop.log, counter),
                blobs=CountedBlobs(loop.blobs, counter),
            )
        await run_turn(SESSION, SMALL, deps)

    with contextlib.suppress(Killed):
        asyncio.run(process())


def fresh() -> Loop:
    loop = reading(ModelByRequest(Reader(PAGES_FOR_KILLS)))

    async def fill() -> None:
        accepted = await loop.inbox.accept(inbound("n1", "Read the book."))
        assert not isinstance(accepted, Failure), accepted

    asyncio.run(fill())
    return loop


def events_of(loop: Loop) -> tuple[Event, ...]:
    return asyncio.run(loop.events(SESSION))


def writes() -> tuple[list[tuple[str, object]], list[tuple[int, str]]]:
    loop = fresh()
    counter = Counter()
    run_on(loop, counter)
    numbered = [
        (number, name)
        for number, name in enumerate(counter.names, start=1)
        if name.startswith(("log.append", "blobs.put"))
    ]
    return story(events_of(loop)), numbered


def test_a_kill_at_any_write_leaves_a_log_that_ends_as_with_no_kill() -> None:
    baseline, numbered = writes()
    kinds = {name for _, name in numbered}
    # The run reaches every write the context step makes.
    assert {
        "blobs.put",
        "log.append context_trimmed",
        "log.append compaction_request",
        "log.append compaction",
    } <= kinds
    for number, name in numbered:
        for when in ("before", "after"):
            loop = fresh()

            async def kill(
                at: int,
                moment: When,
                called: str,
                point: tuple[int, str] = (
                    number,
                    when,
                ),
            ) -> None:
                del called
                if (at, moment) == point:
                    raise Killed

            run_on(loop, Counter(hook=kill))
            run_on(loop, None)
            events = events_of(loop)
            where = f"killed {when} call {number}, {name}"
            assert story(events) == baseline, where
            for event in events:
                for handle in listed(event):
                    assert asyncio.run(loop.blobs.exists(handle)) is True, where
            asked_again = sum(e.type == "compaction_request" for e in events) - sum(
                e.type == "compaction" for e in events
            )
            # Only a kill between a summary's request and its reply leaves a
            # request with no reply, and then just the one.
            assert asked_again in (0, 1), where
            assert asked_again == 0 or name in (
                "log.append compaction_request",
                "log.append compaction",
            ), where


# A stop, a failed summary, a refusal and a kept run.


class StopDuringSummary:
    """A model that, asked for a summary, gets a stop and then waits for ever."""

    def __init__(self, inner: ModelByRequest, loop: Loop, begun: str) -> None:
        self.inner, self.loop, self.begun = inner, loop, begun
        self.summaries = 0

    @property
    def profile(self) -> ModelProfile:
        return self.inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        if is_summary(request):
            self.summaries += 1
            if self.begun:
                yield TextEvent(index=0, text=self.begun)
            await stop_now(self.loop, "s1")
            await asyncio.Event().wait()
        async for event in self.inner.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self.inner.count_tokens(request)


@pytest.mark.parametrize("begun", ["", "Half a sum"])
def test_a_stop_during_the_summary_call_saves_nothing_more_and_ends_cancelled(
    begun: str,
) -> None:
    async def scenario() -> None:
        inner = ModelByRequest(Reader(24))
        loop = reading(inner)
        model = StopDuringSummary(inner, loop, begun)
        loop = dataclasses.replace(loop, model=model)
        ended = await asked(loop)
        assert isinstance(ended, TurnEnd) and ended.reason == "cancelled", ended
        assert model.summaries == 1
        events = await loop.events(SESSION)
        assert types(events)[-5:] == [
            "compaction_request",
            "cancelled",
            "check_verdict",
            "reply_ready",
            "run_end",
        ]
        assert "compaction" not in types(events)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("summary", "why"),
    [
        (ScriptedReply((), "end"), harness_texts.SUMMARY_EMPTY),
        (
            ScriptedReply((TextPart("Half a sum"),), "max_output"),
            harness_texts.SUMMARY_CUT_OFF,
        ),
        (
            ScriptedReply(
                (ToolCallPart(id="x1", name="page", arguments={"n": 1}),), "tool_calls"
            ),
            harness_texts.SUMMARY_CALLED_A_TOOL,
        ),
    ],
)
def test_a_failed_summary_ends_the_run_with_its_notice_and_runs_no_tool(
    summary: ScriptedReply, why: str
) -> None:
    async def scenario() -> None:
        model = ModelByRequest(Reader(24, summary))
        loop = reading(model)
        tools = ScriptedTools([ScriptedTool(PAGE, read_page)])
        loop = dataclasses.replace(loop, tools=tools)
        ended = await asked(loop)
        assert isinstance(ended, TurnEnd) and ended.reason == "failed", ended
        events = await loop.events(SESSION)
        assert types(events)[-5:] == [
            "compaction_request",
            "compaction",
            "check_verdict",
            "reply_ready",
            "run_end",
        ]
        assert events[-1].payload["detail"] == "compaction_failed"
        assert [r.text for r in await loop.due()] == [
            harness_texts.compaction_failed_notice(why)
        ]
        # The pages read before it, each once, and not the summary's call.
        read = sum(e.type == "tool_result" for e in events)
        assert [note.arguments for note in tools.started] == [
            {"n": n} for n in range(1, read + 1)
        ]

    asyncio.run(scenario())


class Refuser:
    """Refuses its first steps as too large, then reads three pages."""

    def __init__(self, times: int) -> None:
        self.times = times
        self.refused = 0

    def __call__(self, request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        if is_summary(request):
            return ScriptedReply((TextPart(SUMMARY),), "end", counted(request))
        if newest_page(request) == 1 and self.refused < self.times:
            self.refused += 1
            return ScriptedBreak((), TOO_LARGE)
        return Reader(3)(request)


def test_one_refusal_as_too_large_gets_one_compaction_and_the_step_again() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Refuser(1))
        loop = reading(model)
        # A limit no request here comes near: only the server refuses.
        ended = await asked(loop, SPEC)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        kinds = types(await loop.events(SESSION))
        assert kinds.count("compaction") == 1
        at = kinds.index("compaction")
        assert kinds[at - 3 : at + 2] == [
            "model_request",
            "model_response",
            "compaction_request",
            "compaction",
            "model_request",
        ]

    asyncio.run(scenario())


def test_a_second_refusal_after_its_compaction_ends_the_run_too_large() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Refuser(2))
        loop = reading(model)
        ended = await asked(loop, SPEC)
        assert isinstance(ended, TurnEnd) and ended.reason == "failed", ended
        events = await loop.events(SESSION)
        assert types(events).count("compaction") == 1
        assert events[-1].payload["detail"] == "model_too_large"

    asyncio.run(scenario())


def test_a_second_refusal_on_a_ladder_moves_the_run_up() -> None:
    async def scenario() -> None:
        local = ModelByRequest(Refuser(2))
        frontier = ModelByRequest(Reader(3))
        loop = reading(local)
        spec = dataclasses.replace(LADDER, context=SMALL.context)
        deps = dataclasses.replace(loop.deps, models={LOCAL: local, FRONTIER: frontier})
        accepted = await loop.inbox.accept(inbound("n1", "Read the book."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        events = await loop.events(SESSION)
        reasons = [e.payload["reason"] for e in events if e.type == "route_decided"]
        assert reasons == ["start", "too_large"]
        assert frontier.requests

    asyncio.run(scenario())


def test_a_kept_run_asks_its_own_local_model_for_the_summary() -> None:
    async def scenario() -> None:
        local = ModelByRequest(Reader(24))
        frontier = ModelByRequest(Reader(24))
        loop = reading(local)
        spec = kept_here(
            dataclasses.replace(LADDER, context=SMALL.context, max_steps=60)
        )
        deps = dataclasses.replace(loop.deps, models={LOCAL: local, FRONTIER: frontier})
        accepted = await loop.inbox.accept(inbound("n1", "Read the book."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        assert any(is_summary(request) for request in local.requests)
        assert frontier.requests == []
        events = await loop.events(SESSION)
        asked_of = [
            e.payload["model_name"]
            for e in events
            if e.type in ("model_request", "compaction_request")
        ]
        assert set(map(str, asked_of)) == {LOCAL}

    asyncio.run(scenario())


# The check of a waiting approval, planted as a safety policy would leave it.


def test_after_a_compaction_the_task_is_pinned_and_the_approved_call_is_recent() -> (
    None
):
    history = History().start("Do the made-up task: tidy the notes.")
    # Results too short to stub, so only a compaction can make room.
    for n in range(1, 21):
        made = call(f"p{n}", "page", n=n)
        history.request()
        history.reply(made, reason="tool_calls")
        history.intent(made)
        history.result(made, page_text(n)[:480])
    approved = call("w1", "write_file", path="notes.txt")
    history.request()
    reply = history.reply(approved, reason="tool_calls")
    history.intent(approved, "reversible_write", "notes.txt")
    history.result(approved, "Wrote notes.txt, once you approved it.")
    front = Front((PAGE,), SPEC.system_texts)
    model = SPEC.models[0]
    given = PlanInput(front, SMALL.context, model, LIMIT, SPEC.model_max_output)
    plan = planned(history.events, given)
    assert isinstance(plan, Compact) and plan.cut <= reply.seq
    history.summarized(plan.cut, TextPart(SUMMARY))
    built = build_request(history.events, front, SMALL.context, model, LIMIT)
    assert not isinstance(built, Failure), built
    first = built.messages[0].parts[0]
    assert isinstance(first, TextPart)
    assert "<user_message>Do the made-up task: tidy the notes.</user_message>" in (
        first.text
    )
    assert built.messages[-2].parts == (approved,)
    result = built.messages[-1].parts[0]
    assert isinstance(result, ToolResultPart)
    assert result.text == "Wrote notes.txt, once you approved it."


def test_only_the_summary_call_has_no_tools_and_asks_for_no_reasoning() -> None:
    async def scenario() -> None:
        model = ModelByRequest(Reader(24))
        here = dataclasses.replace(
            SMALL.models[0],
            profile=dataclasses.replace(
                SMALL.models[0].profile,
                efforts=("none", "low", "high"),
                usual_effort="high",
            ),
        )
        await asked(reading(model), dataclasses.replace(SMALL, models=(here,)))
        summaries = [r for r in model.requests if is_summary(r)]
        steps = [r for r in model.requests if not is_summary(r)]
        assert summaries and steps
        assert all(not r.tools and r.effort == "none" for r in summaries)
        assert all(r.tools and r.effort is None for r in steps)

    asyncio.run(scenario())


class Gulper:
    """Reads twelve pages in one reply, then answers. Sums up when asked."""

    def __call__(self, request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        if is_summary(request):
            return ScriptedReply((TextPart(SUMMARY),), "end", counted(request))
        # Each result is cut to almost nothing here, so they are counted
        # rather than read.
        answered = [
            part
            for message in request.messages
            for part in message.parts
            if isinstance(part, ToolResultPart)
        ]
        if len(answered) == 12:
            return ScriptedReply((TextPart("Read them all."),), "end", counted(request))
        calls = tuple(
            ToolCallPart(id=f"p{n}", name="page", arguments={"n": n})
            for n in range(1, 13)
        )
        return ScriptedReply(calls, "tool_calls", counted(request))


def test_a_reply_of_many_calls_whose_results_overflow_together_ends_well() -> None:
    async def scenario() -> None:
        loop = reading(ModelByRequest(Gulper()))
        ended = await asked(loop)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        kinds = types(await loop.events(SESSION))
        assert "context_too_large" not in kinds
        assert "compaction_request" not in kinds

    asyncio.run(scenario())


def test_each_model_on_the_ladder_is_asked_for_its_own_most_output() -> None:
    async def scenario() -> None:
        local = ModelByRequest(Refuser(2))
        frontier = ModelByRequest(Reader(3))
        loop = reading(local)
        # The local model can write less than the run's cap; the frontier
        # model can write more.
        small = dataclasses.replace(LADDER.models[0].profile, max_output=600)
        models = (dataclasses.replace(LADDER.models[0], profile=small),) + tuple(
            LADDER.models[1:]
        )
        spec = dataclasses.replace(LADDER, context=SMALL.context, models=models)
        assert spec.model_max_output > 600
        assert LADDER.models[1].profile.max_output >= spec.model_max_output
        deps = dataclasses.replace(loop.deps, models={LOCAL: local, FRONTIER: frontier})
        accepted = await loop.inbox.accept(inbound("n1", "Read the book."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        assert local.requests and frontier.requests
        steps = [r for r in local.requests if not is_summary(r)]
        assert {r.max_output for r in steps} == {600}
        assert {r.max_output for r in frontier.requests} == {spec.model_max_output}

    asyncio.run(scenario())
