"""The laws of the context step, over random made-up sessions on three made-up models.

A made-up model replies with reasoning, a text and one to three tool
calls, and reports its prompt by a made-up tokenizer that the estimate
never sees: five kinds of text, each with its own tokens per byte, and
images of many sizes. A
made-up tool gives results of those kinds, from 100 to 30,000
characters. Each law is checked at every model call, from the log as it
stood then.
"""

import asyncio
import dataclasses
import hashlib
import random
import re
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field

import pytest

from lamplighter.adapters import (
    ScriptedBreak,
    ScriptedModel,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
)
from lamplighter.core import NamedModel, TurnEnd, harness_texts, run_turn
from lamplighter.core.context_build import build_request
from lamplighter.core.context_plan import (
    Compact,
    Count,
    PlanInput,
    plan_context,
    plan_counted,
)
from lamplighter.core.prompt_front import Front
from lamplighter.core.prompt_limit import prompt_limit
from lamplighter.core.reductions import reductions_in_force
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import as_sent_back, is_whole
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_images import images_of
from lamplighter.core.transcript import rebuild_messages
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    BlobHandle,
    Event,
    Failure,
    ImagePart,
    JsonObject,
    JsonValue,
    Message,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    ToolSpec,
    Usage,
    from_plain,
    from_stored,
    image_squares,
    output_id,
    saved_json,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import check_request
from tests.model_samples import PROFILE
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import WaitingClock

# The made-up tokenizer: thousandths of a token for each byte, by the kind
# of character. No kind is denser than the fixed rate of two bytes a token,
# so the estimate's fixed rate is always on the safe side of it.
KINDS = {
    "prose": ("abcdefghijklmnopqrstuvwxyz ", 250),
    "code": ("()=;_+-*/<>", 334),
    "json": ('{}[]:,"', 400),
    "numbers": ("0123456789", 455),
    "dense": ("#@%&^~|", 500),
}
WEIGHT = {char: weight for chars, weight in KINDS.values() for char in chars}
OTHER_WEIGHT = 500
TOO_LARGE = Failure(
    kind="too_large", effect="none", message="The prompt is too long.", source="t"
)


def true_tokens_of(texts: Sequence[str]) -> int:
    total = sum(WEIGHT.get(char, OTHER_WEIGHT) for text in texts for char in text)
    return -(-total // 1_000)


def request_texts(request: ModelRequest) -> list[str]:
    """Every text the estimate counts, as `token_estimate` reads them."""
    texts = list(request.system)
    for tool in request.tools:
        texts += [tool.name, tool.description, saved_json(tool.arguments_schema)]
    for message in request.messages:
        for part in message.parts:
            texts += part_texts(part)
    return texts


def part_texts(part: Part) -> list[str]:
    match part:
        case TextPart():
            return [part.text]
        case ImagePart():
            # Two bytes stand for each of its tokens.
            return ["xx" * image_squares(part.width, part.height)]
        case ToolResultPart():
            images = [text for shown in part.images for text in part_texts(shown)]
            return [part.text, part.call_id, *images]
        case ToolCallPart():
            arguments = part.raw_arguments or "" if part.arguments is None else ""
            if part.arguments is not None:
                arguments = saved_json(part.arguments)
            return [part.name, part.id, arguments]
        case ReasoningPart():
            return [part.text, saved_json(part.opaque)]


def true_tokens(request: ModelRequest) -> int:
    return true_tokens_of(request_texts(request))


def made_up_text(rng: random.Random, kind: str, size: int) -> str:
    chars, _ = KINDS[kind]
    return "".join(rng.choice(chars) for _ in range(size))


FETCH = ToolSpec(
    "fetch",
    "Fetch a made-up text.",
    {
        "type": "object",
        "properties": {
            "kind": {"type": "string"},
            "size": {"type": "integer"},
            "seed": {"type": "integer"},
        },
    },
)


async def fetch(arguments: JsonObject) -> ToolResult:
    kind, size, seed = arguments["kind"], arguments["size"], arguments["seed"]
    assert isinstance(kind, str) and isinstance(size, int) and isinstance(seed, int)
    text = made_up_text(random.Random(seed), kind, size)
    images = made_up_images(random.Random(seed))
    return ToolResult(text=text, is_error=False, effect="none", images=images)


def made_up_images(rng: random.Random) -> tuple[ImagePart, ...]:
    """Give no images to most messages and results, and one to three to the others."""
    if rng.random() < 0.6:
        return ()
    found: list[ImagePart] = []
    for _ in range(rng.randint(1, 3)):
        sha256 = hashlib.sha256(rng.randbytes(8)).hexdigest()
        handle = BlobHandle(sha256, rng.randint(1_000, 10**6), "image/png")
        width, height = (28 * rng.randint(1, 45) for _ in range(2))
        found.append(ImagePart(handle, width, height))
    return tuple(found)


def asked_words(request: ModelRequest) -> int:
    """Give the words a summary request asks to stay under."""
    length = request.messages[-1].parts[-2]
    assert isinstance(length, TextPart), length
    found = re.search(r"under (\d+) words", length.text)
    assert found is not None, length.text
    return int(found.group(1))


def is_summary(request: ModelRequest) -> bool:
    return request.messages[-1].parts[-1] == TextPart(harness_texts.SUMMARY_INSTRUCTION)


@dataclass(frozen=True, slots=True)
class Machine:
    """One of the three made-up models of the laws, with its window and output."""

    name: str
    window: int
    output: int

    def spec(self) -> RunSpec:
        profile = dataclasses.replace(
            PROFILE, window=self.window, max_output=self.output, images=True
        )
        return dataclasses.replace(
            SPEC,
            models=(NamedModel(SPEC.models[0].name, profile, None),),
            model_max_output=self.output,
            max_steps=40,
            max_tokens=10**12,
            max_micro_dollars=10**12,
        )

    @property
    def limit(self) -> int:
        return prompt_limit(self.window, self.output, SPEC.context.max_prompt_tokens)


MACHINES = (
    Machine("small", 16_000, 4_000),
    Machine("local", 65_536, 16_000),
    Machine("capped", 200_000, 16_000),
)


@dataclass
class Asked:
    """One model call: its request and the log as it stood when it was made."""

    request: ModelRequest
    events: tuple[Event, ...]


@dataclass
class Writer:
    """The made-up model: it reads `steps` times in a run, then answers."""

    rng: random.Random
    window: int
    refused: list[ModelRequest] = field(default_factory=list[ModelRequest])
    steps: int = 0
    thoughts: int = 0
    calls: int = 0

    def __call__(self, request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        tokens = true_tokens(request)
        counted = Usage(tokens, 0, 0, 20)
        if tokens + request.max_output > self.window:
            # As a real server does: the prompt and the output must fit.
            self.refused.append(request)
            return ScriptedBreak((), TOO_LARGE)
        if is_summary(request):
            # A model that keeps to the words it was asked for, at about
            # six bytes a word.
            size = self.rng.randint(50, asked_words(request) * 6)
            summary = made_up_text(self.rng, "prose", size).strip() or "x"
            return ScriptedReply((TextPart(summary),), "end", counted)
        self.thoughts += 1
        thought = ReasoningPart(
            f"thought-{self.thoughts} " + made_up_text(self.rng, "prose", 200),
            "scripted",
            {"n": self.thoughts},
        )
        if self.steps <= 0:
            return ScriptedReply((thought, TextPart("All read.")), "end", counted)
        self.steps -= 1
        parts: list[ToolCallPart] = []
        for _ in range(self.rng.randint(1, 3)):
            self.calls += 1
            kind = self.rng.choice(tuple(KINDS))
            arguments: JsonObject = {
                "kind": kind,
                "size": self.rng.choice((100, 600, 2_000, 6_000, 15_000, 30_000)),
                "seed": self.calls,
            }
            parts.append(ToolCallPart(f"c{self.calls}", "fetch", arguments))
        said = TextPart(made_up_text(self.rng, "prose", 80))
        return ScriptedReply((thought, said, *parts), "tool_calls", counted)


class Watching:
    """The made-up model, with the log read at each call. Satisfies ModelClient."""

    def __init__(
        self, writer: Writer, profile: ModelProfile, session: "Session"
    ) -> None:
        self.writer, self._profile, self.session = writer, profile, session

    @property
    def profile(self) -> ModelProfile:
        return self._profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        check_request(request)
        read = await self.session.loop.log.read(SESSION, 0)
        assert not isinstance(read, Failure), read
        self.session.asked.append(Asked(request, read))
        reply = self.writer(request)
        if isinstance(reply, ScriptedReply):
            for part in reply.parts:
                if isinstance(part, ReasoningPart):
                    self.session.made_in[part.text] = request
        played = ScriptedModel(self._profile, [reply], random.Random(0))
        async for event in played.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        if self.session.counts:
            return true_tokens(request)
        return Failure("unavailable", "none", "Made-up: no count.", "made-up")


@dataclass
class Session:
    """One random session: its runs, the calls made, and what the laws found."""

    machine: Machine
    seed: int
    loop: Loop = field(init=False)
    asked: list[Asked] = field(default_factory=list[Asked])
    ended: list[str] = field(default_factory=list[str])
    # Each reasoning part the made-up model wrote, by its text, and the
    # request it answered.
    made_in: dict[str, ModelRequest] = field(default_factory=dict[str, ModelRequest])

    @property
    def counts(self) -> bool:
        """Say whether the server counts. Half the sessions run on one that can't."""
        return self.seed % 2 == 1

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self.writer = Writer(self.rng, self.machine.window)
        profile = self.machine.spec().models[0].profile
        model = Watching(self.writer, profile, self)
        loop = in_memory(model, WaitingClock())
        tools = ScriptedTools([ScriptedTool(FETCH, fetch, output_cap=40_000)])
        self.loop = dataclasses.replace(loop, tools=tools)

    async def play(self, runs: int) -> None:
        spec = self.machine.spec()
        for number in range(runs):
            after_too_large = bool(self.ended) and self.ended[-1] == "context_too_large"
            if after_too_large:
                text = made_up_text(self.rng, "prose", 2_000)
            elif self.rng.random() < 0.15:
                # A long message of yours, which may not fit beside the front.
                text = made_up_text(self.rng, "dense", 30_000)
            else:
                text = made_up_text(self.rng, "prose", self.rng.randint(10, 400))
            self.writer.steps = self.rng.randint(1, 10)
            images = () if after_too_large else made_up_images(self.rng)
            made = dataclasses.replace(inbound(f"m{number}", text), images=images)
            accepted = await self.loop.inbox.accept(made)
            assert not isinstance(accepted, Failure), accepted
            ended = await run_turn(SESSION, spec, self.loop.deps)
            assert isinstance(ended, TurnEnd), ended
            events = await self.loop.events(SESSION)
            detail = events[-1].payload.get("detail")
            assert ended.reason in ("done", "failed"), (ended, detail)
            self.ended.append(str(detail) if ended.reason == "failed" else "done")
            if after_too_large:
                # 10. A short message after a run that ended too large.
                assert self.ended[-1] != "context_too_large", self.seed


def front_of(machine: Machine) -> Front:
    return Front((FETCH,), machine.spec().system_texts)


def plan_input(machine: Machine) -> PlanInput:
    spec = machine.spec()
    return PlanInput(
        front_of(machine),
        spec.context,
        spec.models[0],
        machine.limit,
        spec.model_max_output,
    )


def before_the_call(events: tuple[Event, ...]) -> tuple[Event, ...]:
    # The log is read after the request event is saved, which changes no
    # build: a request adds nothing to the history, and one with no reply
    # is no anchor.
    assert events[-1].type in ("model_request", "compaction_request")
    return events[:-1]


def open_run(events: Sequence[Event]) -> Sequence[Event]:
    for place in range(len(events) - 1, -1, -1):
        if events[place].type == RUN_END:
            return ()
        if events[place].type == RUN_STARTED:
            return events[place:]
    return ()


def all_texts(request: ModelRequest) -> str:
    return "\n".join(
        part.text
        for message in request.messages
        for part in message.parts
        if isinstance(part, TextPart)
    )


def check_step(session: Session, asked: Asked) -> None:
    machine, request = session.machine, asked.request
    events = before_the_call(asked.events)
    saved = asked.events[-1]
    # 1. The same events, front, settings and model give the same request.
    spec = machine.spec()
    built = build_request(
        events, front_of(machine), spec.context, spec.models[0], machine.limit
    )
    assert not isinstance(built, Failure), built
    again = built.request(request.max_output, request.deadline_ms, request.retries)
    assert saved_json(again) == saved_json(request)
    # 4. The estimate is at or under the limit, and not under the true count.
    estimate = saved.payload["estimate"]
    assert isinstance(estimate, int) and estimate <= machine.limit
    assert true_tokens(request) <= estimate
    # 5. Your messages of the open run, word for word, and its newest reply.
    run = open_run(events)
    texts = all_texts(request)
    for event in run:
        if event.type == USER_MESSAGE:
            said = event.payload["text"]
            assert isinstance(said, str) and said in texts
    check_images(session, events, request)
    newest = reductions_in_force(events).newest
    replies = [
        event
        for event in run
        if event.type == "model_response"
        and is_whole(from_stored(Reply, event.payload))
    ]
    if replies:
        reply = replies[-1]
        message = as_sent_back(from_stored(Reply, reply.payload).message)
        if reply.seq < newest:
            kept = tuple(p for p in message.parts if not isinstance(p, ReasoningPart))
            message = Message(message.role, kept)
        assert message in request.messages
    # 8. No reasoning of a reply saved before the newest reduction.
    for message in request.messages:
        for part in message.parts:
            if isinstance(part, ReasoningPart):
                assert thought_seq(events, part) > newest


def check_images(
    session: Session, events: Sequence[Event], request: ModelRequest
) -> None:
    # 12. Every image comes after its own label and before a text, under the
    # one number it has in the whole session. Those of your messages since
    # the newest cut are all there, and so is a line on each of a tool's.
    results = all_result_images(request)
    named: dict[str, ImagePart] = {}
    cut = reductions_in_force(events).cut
    since: list[ImagePart] = []
    for event in events:
        if event.type not in (USER_MESSAGE, "tool_result"):
            continue
        for image in images_of(event.payload):
            label = harness_texts.image_label(len(named) + 1, image.width, image.height)
            named[label] = image
            if event.seq >= cut and event.type == USER_MESSAGE:
                since.append(image)
            elif event.seq >= cut:
                assert f"[Image {len(named)}, " in results, session.seed
    shown: list[ImagePart] = []
    for message in request.messages:
        shown += in_order_with_labels(message.parts, named)
        for part in message.parts:
            if isinstance(part, ToolResultPart):
                in_order_with_labels(part.images, named)
    assert shown[len(shown) - len(since) :] == since, session.seed


def in_order_with_labels(
    parts: Sequence[Part], named: dict[str, ImagePart]
) -> list[ImagePart]:
    shown: list[ImagePart] = []
    for place, part in enumerate(parts):
        if isinstance(part, ImagePart):
            label, after = parts[place - 1], parts[place + 1]
            assert isinstance(label, TextPart) and named[label.text] == part
            assert isinstance(after, TextPart)
            shown.append(part)
    return shown


def all_result_images(request: ModelRequest) -> str:
    return "\n".join(
        shown.text
        for message in request.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
        for shown in part.images
        if isinstance(shown, TextPart)
    )


def thought_seq(events: Sequence[Event], part: ReasoningPart) -> int:
    for event in events:
        if event.type == "model_response":
            reply = from_stored(Reply, event.payload)
            if part in reply.message.parts:
                return event.seq
    raise AssertionError("a reasoning part with no reply")


def check_summary(session: Session, asked: Asked) -> None:
    machine, request = session.machine, asked.request
    events = before_the_call(asked.events)
    saved = asked.events[-1]
    # 1. The plan gives the same summary request again.
    plan = plan_context(events, plan_input(machine))
    if isinstance(plan, Count):
        tokens = plan.built.estimate
        if session.counts:
            tokens = true_tokens(plan.built.request(1, 1, 0))
        plan = plan_counted(events, plan_input(machine), plan, tokens)
    assert isinstance(plan, Compact), plan
    assert plan.request.messages == request.messages
    assert plan.max_output == request.max_output
    # 4. With its output, the summary request fits the window by a safe count.
    estimate = saved.payload["estimate"]
    assert isinstance(estimate, int)
    assert true_tokens(request) <= estimate
    assert estimate + request.max_output <= machine.window


def check_ids(session: Session, asked: Asked) -> None:
    # 9. Each id a request names is a blob some saved event lists.
    handles = [from_plain(BlobHandle, item) for e in asked.events for item in _blobs(e)]
    listed = {output_id(handle): handle for handle in handles}
    for found in re.findall(
        r"(?:id |saved as )([0-9a-f]{32}-[0-9a-f]{32}-\d+)",
        " ".join(request_texts(asked.request)),
    ):
        assert found in listed, session.seed
        there = asyncio.run(session.loop.blobs.exists(listed[found]))
        assert there is True


def _blobs(event: Event) -> list[JsonValue]:
    found = event.payload.get("blobs")
    return list(found) if isinstance(found, list) else []


def check_session(session: Session) -> None:
    steps = [a for a in session.asked if not is_summary(a.request)]
    # 2. The front is the same bytes at every step of the session.
    fronts = {
        hashlib.sha256(
            saved_json((a.request.system, a.request.tools)).encode()
        ).hexdigest()
        for a in steps
    }
    assert len(fronts) == 1
    # 3. Every call has one result and every result its call, by the check
    # the scripted model makes of each request, and here once more.
    for asked in session.asked:
        check_pairs(asked.request)
        check_ids(session, asked)
        if is_summary(asked.request):
            check_summary(session, asked)
        else:
            check_step(session, asked)
    check_prefixes(session, steps)
    check_binding(session)
    # No kind of text is denser than the fixed rate, so a safe estimate
    # under the limit leaves no request for the server to refuse.
    assert session.writer.refused == [], session.seed
    # 6. The log rebuilt gives the full history, whatever was reduced.
    events = asyncio.run(session.loop.events(SESSION))
    shown = rebuild_messages(events)
    assert not isinstance(shown, Failure)
    plain = [e for e in events if e.type not in REDUCTIONS]
    assert rebuild_messages(plain) == shown
    spec = session.machine.spec()
    whole = build_request(
        plain, front_of(session.machine), spec.context, spec.models[0], 10**9
    )
    assert not isinstance(whole, Failure)
    # A limit the session never had shows its history under another hash,
    # so the replies go back without their reasoning, and nothing else.
    assert whole.messages == without_reasoning(shown)


def without_reasoning(messages: Sequence[Message]) -> tuple[Message, ...]:
    return tuple(
        Message(
            message.role,
            tuple(p for p in message.parts if not isinstance(p, ReasoningPart)),
        )
        for message in messages
    )


REDUCTIONS = (
    "context_trimmed",
    "compaction_request",
    "compaction",
    "context_too_large",
)


def check_pairs(request: ModelRequest) -> None:
    for place, message in enumerate(request.messages):
        if message.role != "assistant":
            continue
        calls = [p.id for p in message.parts if isinstance(p, ToolCallPart)]
        after = (
            request.messages[place + 1] if place + 1 < len(request.messages) else None
        )
        results = (
            [p.call_id for p in after.parts if isinstance(p, ToolResultPart)]
            if after is not None
            else []
        )
        assert sorted(calls) == sorted(results)


def check_prefixes(session: Session, steps: Sequence[Asked]) -> None:
    # 7. Between two reductions, each request starts with the whole of the
    # one before it, in a new run too.
    for before, after in zip(steps, steps[1:], strict=False):
        between = after.events[len(before.events) :]
        if any(event.type in REDUCTIONS for event in between):
            continue
        # Compared block by block, as the provider's cache reads it: a note
        # that joins the last message of yours after a failed run keeps the
        # blocks before it.
        earlier = blocks(before.request)
        assert blocks(after.request)[: len(earlier)] == earlier, session.seed


def check_binding(session: Session) -> None:
    # 11. A reasoning part goes back only after the same front and the same
    # messages as the request it answered, since the provider signs it with
    # those and refuses a request where they differ.
    for asked in session.asked:
        request = asked.request
        for place, message in enumerate(request.messages):
            for part in message.parts:
                if not isinstance(part, ReasoningPart):
                    continue
                origin = session.made_in[part.text]
                assert (request.system, request.tools) == (
                    origin.system,
                    origin.tools,
                ), session.seed
                assert request.messages[:place] == origin.messages, session.seed


def blocks(request: ModelRequest) -> list[tuple[str, Part]]:
    return [(m.role, part) for m in request.messages for part in m.parts]


SESSIONS = 4
RUNS = 5


@pytest.mark.parametrize("machine", MACHINES, ids=[m.name for m in MACHINES])
def test_the_laws_hold_over_random_sessions(machine: Machine) -> None:
    reduced = 0
    for seed in range(SESSIONS):
        session = Session(machine, seed)
        asyncio.run(session.play(RUNS))
        check_session(session)
        events = asyncio.run(session.loop.events(SESSION))
        reduced += sum(e.type in ("context_trimmed", "compaction") for e in events)
    # The sessions reach the reductions the laws are about.
    assert reduced > 0
