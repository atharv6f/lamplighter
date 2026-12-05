"""The context step against the real Anthropic API. They cost money and need a key.

The default test run leaves these out. Run each by hand:

    uv run --env-file .env pytest -m live -s tests/live/test_cache_live.py::NAME

Each runs the real loop in memory on the settings' frontier model, with a
made-up front and a made-up tool that reads pages of made-up text. A
history too long to pay for live is played first by a scripted model,
whose replies report no counts, so the estimate reads them at the fixed
rate. The real model takes over at the first reduction, or when the
script runs out, and answers every summary call. Once the reduction a
test is about is saved, the tool says there are no more pages, so the run
ends soon after it. Each test prints what it measured and what its calls
cost, and every run stops at its own money limit. A call the API's safety
check refuses fails the test, with the place it was saved.

- `test_three_steps`: three runs of one step each. The second and third
  replies must read at least the front from the cache. About 3 cents.
- `test_after_a_trim` and `test_after_a_compaction`: a limit of 12,000
  tokens, and a step right after the reduction, in a tool loop whose
  newest reply lost its reasoning to it. Both must be accepted and whole.
  Two short scripted steps, then the real model reads pages. For the
  trim, pages of 4,000 characters grow the history to the limit, in
  about 4 steps and 15 cents. The real estimate counts most text high,
  so the history must grow past the real count first. For the summary,
  the step after the first live reply that reasons is answered as the
  API answers a prompt over its limit, so the loop sums up at once and
  makes the step again: about 4 live calls and 10 cents. Each stops at
  $1.
- `test_compaction`: a made-up history of about 60,000 tokens is summed
  up. The summary must be whole and the request after it must fit. The
  summary call asks for no cache, so it must write none, and the next
  step, the first live call with the agent's front, must write it. Its
  words against the words asked for are printed, not checked. About 40
  to 60 cents, since the summary call reads nothing from the cache.

A long scripted reply is kept out of every history the real model reads
before a summary: five of 3,000 characters were refused by the API's
check for reasoning written out as text, though two of 200 were not.

A cache read is measured by the hints, not by a count of the front: no
hint comes before the end of the system text, so any read of the cache
reads the whole front. A count of the front alone takes
in some of the API's own wrapping, which the cache does not count.
"""

import asyncio
import dataclasses
import random
import re
from collections.abc import AsyncGenerator, Callable, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import (
    ScriptedBreak,
    ScriptedModel,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
    SystemClock,
)
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models
from lamplighter.core import NamedModel, TurnEnd, harness_texts, run_turn
from lamplighter.core.event_types import (
    COMPACTION,
    CONTEXT_TOO_LARGE,
    CONTEXT_TRIMMED,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.reductions import summary_of
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    ErrorEvent,
    Event,
    Failure,
    JsonObject,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    ReasoningPart,
    Secret,
    StopEvent,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    Usage,
    from_stored,
)
from tests.loop_kit import Loop, in_memory
from tests.run_history import MODEL_NAME, SESSION, SPEC, inbound

pytestmark = pytest.mark.live

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"

# A front long enough to be cached: the API caches nothing below a few
# hundred tokens, and gives no error when it does not.
FRONT_TEXT = "You read made-up reports for a made-up office.\n" + "\n".join(
    f"Rule {n}: when a report has {n} pages, say so before reading page {n}."
    for n in range(1, 61)
)
# The ask names work to do, the main lines of each page and a sum of its
# numbers, and never asks the model to write out how it thinks: the API's
# safety check refuses a request that reads as asking for its reasoning in
# the reply's text. The sum is there so the model has something to think
# about, and a reply before a reduction has reasoning to lose.
ASK = (
    "Read the pages of the made-up report with read_page, page 1 first, one"
    " page per reply, until it says there are no more pages. In each reply,"
    " copy out the main lines of the page before, then read the next one."
    " At the end, tell me in one line how many pages you read and the sum"
    " of all the numbers on them."
)
READ_PAGE = ToolSpec(
    "read_page",
    "Read one page of the made-up report.",
    {
        "type": "object",
        "properties": {"page": {"type": "integer"}},
        "required": ["page"],
    },
)
# Each page names how many there are, so the model reads on rather than
# deciding the report has ended.
PAGES = 60
NO_MORE = "There are no more pages. Answer now."
REDUCTIONS = (CONTEXT_TRIMMED, COMPACTION)
# Replies of the scripted model report no input counts, so they are never
# an anchor and the estimate reads them at the fixed rate.
NOT_COUNTED = Usage(None, None, None, 5)
# The made-up report is plain English sentences about a made-up office,
# like the text a real session holds.
TEAMS = ["The north office", "The audit team", "The front desk", "The night shift"]
DID = ["filed", "checked", "stamped", "sorted", "counted", "sent back"]
THINGS = ["forms", "invoices", "folders", "receipts", "memos", "ledgers"]
WHEN = ["before noon", "on Tuesday", "for the third quarter", "after the review"]


def prose(seed: int, size: int) -> str:
    rng = random.Random(seed)
    sentences: list[str] = []
    length = 0
    while length < size:
        sentence = (
            f"{rng.choice(TEAMS)} {rng.choice(DID)} {rng.randint(2, 999)}"
            f" {rng.choice(THINGS)} {rng.choice(WHEN)}."
        )
        sentences.append(sentence)
        length += len(sentence) + 1
    return " ".join(sentences)[:size]


def is_summary(request: ModelRequest) -> bool:
    last = request.messages[-1].parts[-1]
    return last == TextPart(harness_texts.SUMMARY_INSTRUCTION)


def seed_steps(count: int, notes: int) -> list[ScriptedReply]:
    """Scripted steps that read pages 1 on, each with `notes` characters of text."""
    return [
        ScriptedReply(
            (
                TextPart(f"Main lines of page {page - 1}: " + prose(-page, notes)),
                ToolCallPart(f"seed_{page}", "read_page", {"page": page}),
            ),
            "tool_calls",
            NOT_COUNTED,
        )
        for page in range(1, count + 1)
    ]


class Played:
    """One session on the real loop, with the page tool and a seed first.

    Satisfies ModelClient, as the loop's model. A step's call goes to the
    seed while it lasts and no reduction is saved, and every other call to
    the real model. The tool says there are no more pages once an event
    of the kind `stop_on` is saved.
    """

    def __init__(
        self,
        live: ModelClient,
        seed: Sequence[ScriptedReply],
        page_size: int,
        stop_on: str,
    ) -> None:
        self._live = live
        self._seed = list(seed)
        self._page_size = page_size
        self._stop_on = stop_on
        self.summary_asks: list[ModelRequest] = []
        self.live_calls = 0
        tools = ScriptedTools([ScriptedTool(READ_PAGE, self._read_page)])
        self.loop: Loop = in_memory(self, SystemClock(), tools)

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        types = {event.type for event in await self.events()}
        if self._seed and not types & set(REDUCTIONS) and not is_summary(request):
            turn = self._seed.pop(0)
            played = ScriptedModel(self.profile, [turn], random.Random(0))
            async for event in played.stream(request):
                yield event
            return
        self.live_calls += 1
        if is_summary(request):
            self.summary_asks.append(request)
        async for event in self._live.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(request)

    async def events(self) -> tuple[Event, ...]:
        return await self.loop.events(SESSION)

    async def run(self, spec: RunSpec, text: str, native_id: str) -> TurnEnd:
        accepted = await self.loop.inbox.accept(inbound(native_id, text))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, self.loop.deps)
        assert isinstance(ended, TurnEnd), ended
        last = (await self.events())[-1]
        print(f"the run ended {ended.reason} {last.payload.get('detail')}")
        return ended

    async def _read_page(self, arguments: JsonObject) -> ToolResult:
        if any(event.type == self._stop_on for event in await self.events()):
            return ToolResult(text=NO_MORE, is_error=False, effect="none")
        page = arguments.get("page")
        number = page if isinstance(page, int) else 0
        text = f"Page {number} of {PAGES}: " + prose(number, self._page_size)
        return ToolResult(text=text, is_error=False, effect="none")


# The API's answer to a prompt over its limit, played by the test.
TOO_LARGE = Failure(
    kind="too_large", effect="none", message="The prompt is too long.", source="test"
)
# Live replies with no reasoning before a forced test stops reading: every
# first live step so far had some.
MOST_TRIES = 4


class RefusedOnce(Played):
    """A session whose step after the first live tool call that reasons is too large.

    The loop answers that failure with a summary and the same step again,
    as it would for a real prompt over the API's limit, so the reply that
    reasoned loses its reasoning to the summary. Only a whole reply that
    calls a tool counts, since only that one is kept for the step after.
    The tool says there are no more pages after the summary, or once
    `MOST_TRIES` live calls have been made with none that counts.
    """

    def __init__(self, live: ModelClient) -> None:
        super().__init__(live, seed_steps(2, 200), 2_000, COMPACTION)
        self.reasoned: Reply | None = None
        self.again: ModelRequest | None = None

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        found = replies(await self.events())
        newest = found[-1][1] if found else None
        if self.reasoned is None and newest is not None and reasons_to_call(newest):
            self.reasoned = newest
            refused = ScriptedBreak((), TOO_LARGE)
            played = ScriptedModel(self.profile, [refused], random.Random(0))
            async for event in played.stream(request):
                yield event
            return
        later = self.reasoned is not None and self.again is None
        if later and not is_summary(request):
            self.again = request
        async for event in super().stream(request):
            yield event

    async def _read_page(self, arguments: JsonObject) -> ToolResult:
        if self.reasoned is None and self.live_calls >= MOST_TRIES:
            return ToolResult(text=NO_MORE, is_error=False, effect="none")
        return await super()._read_page(arguments)


def reasons_to_call(reply: Reply) -> bool:
    reasoned = any(isinstance(part, ReasoningPart) for part in reply.message.parts)
    return reasoned and is_whole(reply) and bool(tool_calls(reply))


@pytest.fixture
def config() -> Config:
    return load_config(SETTINGS)


def spec_for(
    config: Config, max_prompt_tokens: int, max_steps: int, most_micro_dollars: int
) -> RunSpec:
    entry = config.default_model()
    return dataclasses.replace(
        SPEC,
        models=(NamedModel(MODEL_NAME, entry.profile, entry.prices),),
        system_texts=(FRONT_TEXT,),
        context=dataclasses.replace(
            config.context, max_prompt_tokens=max_prompt_tokens
        ),
        max_steps=max_steps,
        max_tokens=10_000_000,
        max_micro_dollars=most_micro_dollars,
        model_max_output=config.run.model_max_output,
    )


def replies(events: Sequence[Event]) -> list[tuple[Event, Reply]]:
    return [
        (event, from_stored(Reply, event.payload))
        for event in events
        if event.type == MODEL_RESPONSE
    ]


def reads_the_front(read: int | None) -> bool:
    """Say whether a cache read took in the front, as the docstring explains."""
    return isinstance(read, int) and read > 0


def show(events: Sequence[Event], played: Played) -> None:
    total = 0
    for event, reply in replies(events):
        reasoning = sum(isinstance(p, ReasoningPart) for p in reply.message.parts)
        cost = event.payload.get("cost_micro_dollars")
        total += cost if isinstance(cost, int) else 0
        print(f"seq {event.seq}: {reply.usage}, reasoning parts {reasoning}")
    for event in events:
        if event.type == COMPACTION:
            cost = event.payload.get("cost_micro_dollars")
            total += cost if isinstance(cost, int) else 0
    kinds = [e.type for e in events if e.type in (*REDUCTIONS, CONTEXT_TOO_LARGE)]
    print(
        f"reductions {kinds}, live calls {played.live_calls}, cost ${total / 1e6:.4f}"
    )


def no_refusal(events: Sequence[Event]) -> None:
    """Fail plainly when the API's safety check refused a call, whatever the test."""
    for event in events:
        if event.type not in (MODEL_RESPONSE, COMPACTION):
            continue
        end = from_stored(Reply, event.payload).end
        if isinstance(end, StopEvent) and end.reason == "refused":
            pytest.fail(
                f"the model refused the call saved at seq {event.seq}:"
                f" {end.provider_reason}"
            )


def around(events: Sequence[Event], kind: str) -> tuple[Reply, Reply]:
    """Give the newest reply before the first event of `kind`, and the next one."""
    found = next((event for event in events if event.type == kind), None)
    assert found is not None, f"inconclusive: the run saved no {kind}"
    before = [reply for event, reply in replies(events) if event.seq < found.seq]
    after = [reply for event, reply in replies(events) if event.seq > found.seq]
    assert before and after, f"no step on both sides of the {kind}"
    return before[-1], after[0]


def check_accepted(reply: Reply) -> None:
    if isinstance(reply.end, ErrorEvent):
        failure = reply.end.failure
        pytest.fail(
            f"refused: {failure.kind}: {failure.message} {dict(failure.detail)}"
        )
    assert is_whole(reply), reply


def check_summary(events: Sequence[Event], played: Played, limit: int) -> Event:
    """Check the first compaction holds a summary the next request fits under.

    The length is asked for in words, not cut, so a model may write past
    it. The words against the ask are printed as a measurement. The test
    holds the summary to what the plan relies on: it is whole, it ended
    under the call's allowance, and the request built on it fits under the
    limit with no further reduction.
    """
    summary = next((event for event in events if event.type == COMPACTION), None)
    assert summary is not None, "inconclusive: the run saved no compaction"
    reply = from_stored(Reply, summary.payload)
    asked = played.summary_asks[0]
    output = reply.usage.output if reply.usage else None
    print(f"summary: cap {asked.max_output}, output {output}, end {reply.end}")
    text = summary_of(reply)
    assert text is not None, reply
    assert isinstance(output, int) and output <= asked.max_output
    length = asked.messages[-1].parts[-2]
    assert isinstance(length, TextPart), length
    found = re.search(r"under (\d+) words", length.text)
    assert found is not None, length.text
    words, wanted = len(text.split()), int(found.group(1))
    size = len(text.encode("utf-8"))
    print(f"summary words {words}, asked under {wanted} ({words / wanted:.2f}x)")
    print(f"summary bytes {size}, {size / words:.1f} a word")
    later = [event for event in events if event.seq > summary.seq]
    built = next((event for event in later if event.type == MODEL_REQUEST), None)
    assert built is not None, "no request after the summary"
    estimate = built.payload.get("estimate")
    print(f"the request after the summary: estimate {estimate}, limit {limit}")
    assert isinstance(estimate, int) and estimate <= limit, (estimate, limit)
    assert all(event.seq > built.seq for event in later if event.type in REDUCTIONS)
    return summary


def reasoning_lost(reply: Reply) -> int:
    lost = sum(isinstance(part, ReasoningPart) for part in reply.message.parts)
    print(f"reasoning parts the reduction dropped from the newest reply: {lost}")
    return lost


def test_three_steps(config: Config, anthropic_key: Secret) -> None:
    async def measured() -> tuple[tuple[Event, ...], Played]:
        models = build_models(config, anthropic_key, SystemClock())
        try:
            live = models.clients[config.default_model().name]
            played = Played(live, (), 100, COMPACTION)
            spec = spec_for(config, config.context.max_prompt_tokens, 5, 200_000)
            for number, word in enumerate(("one", "two", "three")):
                await played.run(spec, f"Say {word}. Use no tool.", f"m{number}")
            return await played.events(), played
        finally:
            await models.close()

    events, played = asyncio.run(measured())
    show(events, played)
    no_refusal(events)
    read = [
        reply.usage.cache_read if reply.usage else None for _, reply in replies(events)
    ]
    print(f"cache reads {read}")
    assert len(read) == 3
    assert all(reads_the_front(n) for n in read[1:]), read


def at_twelve_thousand[P: Played](
    config: Config, anthropic_key: Secret, session: Callable[[ModelClient], P]
) -> tuple[tuple[Event, ...], P]:
    async def measured() -> tuple[tuple[Event, ...], P]:
        models = build_models(config, anthropic_key, SystemClock())
        try:
            played = session(models.clients[config.default_model().name])
            await played.run(spec_for(config, 12_000, 40, 1_000_000), ASK, "m1")
            return await played.events(), played
        finally:
            await models.close()

    events, played = asyncio.run(measured())
    show(events, played)
    no_refusal(events)
    return events, played


def test_after_a_trim(config: Config, anthropic_key: Secret) -> None:
    # Large results, which a trim stubs.
    events, _ = at_twelve_thousand(
        config,
        anthropic_key,
        lambda live: Played(live, seed_steps(2, 200), 4_000, CONTEXT_TRIMMED),
    )
    before, after = around(events, CONTEXT_TRIMMED)
    assert reasoning_lost(before), "inconclusive: the reply before had no reasoning"
    check_accepted(after)


def test_after_a_compaction(config: Config, anthropic_key: Secret) -> None:
    # The test, not the history's growth, picks the reply whose reasoning
    # the summary drops: a model asked for no long text reasons on its
    # first live steps, and long text of any kind was refused by the API's
    # check for reasoning written out.
    events, played = at_twelve_thousand(config, anthropic_key, RefusedOnce)
    reasoned = played.reasoned
    assert reasoned is not None, "inconclusive: no live tool call had reasoning"
    check_summary(events, played, 12_000)
    again = played.again
    assert again is not None, "no step after the summary"
    parts = [part for message in again.messages for part in message.parts]
    kept = {part.id for part in parts if isinstance(part, ToolCallPart)}
    calls = {part.id for part in tool_calls(reasoned)}
    assert calls and calls <= kept, "the reply that reasoned was not kept"
    assert not any(isinstance(part, ReasoningPart) for part in parts), parts
    summary = next(event for event in events if event.type == COMPACTION)
    after = [reply for event, reply in replies(events) if event.seq > summary.seq]
    assert after, "no reply after the summary"
    check_accepted(after[0])


def test_compaction(config: Config, anthropic_key: Secret) -> None:
    # About 200,000 characters of notes, all scripted, so the summary call
    # is the first live call and the step after it the second.
    limit = config.context.max_prompt_tokens

    async def measured() -> tuple[tuple[Event, ...], Played]:
        models = build_models(config, anthropic_key, SystemClock())
        try:
            live = models.clients[config.default_model().name]
            played = Played(live, seed_steps(80, 3_000), 300, COMPACTION)
            await played.run(spec_for(config, limit, 100, 1_000_000), ASK, "m1")
            return await played.events(), played
        finally:
            await models.close()

    events, played = asyncio.run(measured())
    show(events, played)
    no_refusal(events)
    asked = next(event for event in events if event.type == "compaction_request")
    print(f"summary request estimate {asked.payload.get('estimate')}")
    summary = check_summary(events, played, limit)
    after = [reply for event, reply in replies(events) if event.seq > summary.seq]
    assert after, "no step after the summary"
    check_accepted(after[0])
    summed = from_stored(Reply, summary.payload).usage
    assert summed is not None and summed.cache_write == 0, summed
    written = after[0].usage.cache_write if after[0].usage else None
    print(f"the step after the summary wrote {written}")
    assert isinstance(written, int) and written > 0, written
