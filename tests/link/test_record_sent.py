"""`record.sent`: what a model was sent at one step, built again from the log."""

import asyncio
import dataclasses
import json

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck, ScriptedReply
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEventLog,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.record_sent import (
    BAD_STEP,
    NO_RUN,
    PARTS_BYTES,
    record_sent,
)
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core import TurnEnd, harness_texts, run_turn
from lamplighter.core.context_build import STUB_OVER_CHARS
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound, settle
from lamplighter.core.prompt_front import front_texts
from lamplighter.core.rebuilt_request import NOT_KEPT, NOT_THE_SAME
from lamplighter.core.token_estimate import front_bytes
from lamplighter.ports import (
    AboutThing,
    CameBefore,
    Event,
    Failure,
    ImagePart,
    Inbound,
    JsonObject,
    ModelRequest,
    NewEvent,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    Usage,
    saved_json,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import FRAME_BYTES, TEXT_CHARS, Refusal
from tests.link.test_notices import context_of
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_context_step import Reader, asked, reading
from tests.test_repair_context import recording
from tests.test_repairs import ROW, SCRIPT_HASH, TIDY, events_of, turn


def _context(
    loop: Loop,
    log: InMemoryEventLog | None = None,
    blobs: InMemoryBlobStore | None = None,
) -> LinkContext:
    parts = RunRecordParts(
        effects=loop.ledger,
        blobs=blobs or loop.blobs,
        undoer=None,
        summarized_by=frozenset(),
    )
    return dataclasses.replace(context_of(log or loop.log), own=OwnParts([parts]))


def _sent(
    context: LinkContext, run_id: str, step: int
) -> records.RecordSentReturns | Refusal | Failure:
    params = records.RecordSentParams(run=run_id, step=step)
    return asyncio.run(record_sent(context, params))


def _found(context: LinkContext, run_id: str, step: int) -> records.RecordSentReturns:
    found = _sent(context, run_id, step)
    assert isinstance(found, records.RecordSentReturns), found
    return found


def _refused(context: LinkContext, run_id: str, step: int) -> Refusal:
    found = _sent(context, run_id, step)
    assert isinstance(found, Refusal), found
    return found


def _events(loop: Loop) -> tuple[Event, ...]:
    return asyncio.run(loop.events(SESSION))


def _run_of(loop: Loop) -> str:
    started = [e for e in _events(loop) if e.type == "run_started"]
    assert len(started) == 1 and started[0].run_id is not None
    return started[0].run_id


def _text_of(part: Part) -> str:
    # A part as the page shows it: a call as its JSON, any other as its text.
    match part:
        case ToolCallPart():
            given = part.raw_arguments if part.arguments is None else part.arguments
            call = {"call": part.name, "id": part.id, "arguments": given}
            return json.dumps(call, ensure_ascii=False)
        case ImagePart():
            size = f"{part.width} by {part.height} pixels"
            return f"[image, {size}, sha256 {part.handle.sha256}]"
        case TextPart() | ToolResultPart() | ReasoningPart():
            return part.text


def _as_parts(request: ModelRequest) -> list[tuple[str, str]]:
    found = [("system", text) for text in request.system]
    for message in request.messages:
        for part in message.parts:
            role = "tool" if isinstance(part, ToolResultPart) else message.role
            found.append((role, _text_of(part)))
    return found


def _shown(found: records.RecordSentReturns) -> list[tuple[str, str]]:
    return [(part.role, part.text.text) for part in found.parts]


def test_every_step_of_a_long_run_is_built_again_as_it_was_sent() -> None:
    # The run reads 24 pages, so it trims and sums up on the way: each
    # request, the summary's too, is shown exactly as the model got it.
    model = ModelByRequest(Reader(24))
    loop = reading(model)
    ended = asyncio.run(asked(loop))
    assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
    context, run_id = _context(loop), _run_of(loop)
    summaries, found = 0, None
    for step, request in enumerate(model.requests, start=1):
        found = _found(context, run_id, step)
        assert _shown(found) == _as_parts(request), step
        assert found.tools == tuple(tool.name for tool in request.tools)
        assert found.model == SPEC.models[0].profile.model
        assert not any(part.text.cut for part in found.parts)
        if not request.tools:
            summaries += 1
            assert found.parts[0].text.text == harness_texts.SUMMARIZER_SYSTEM
    assert summaries > 0
    assert len(model.requests) > 20
    started = next(e for e in _events(loop) if e.type == "run_started")
    assert found is not None
    assert found.config == started.payload["config_id"]


def test_what_was_cut_before_a_step_is_one_line_a_cut() -> None:
    model = ModelByRequest(Reader(24))
    loop = reading(model)
    asyncio.run(asked(loop))
    context, run_id = _context(loop), _run_of(loop)
    lines = [
        [line.text for line in _found(context, run_id, step).removed]
        for step in range(1, len(model.requests) + 1)
    ]
    # The first step cuts nothing; a page over its share is shown shorter
    # with the id of the whole; a trim stubs the older results; and after
    # the summary the older events are shown as it.
    assert lines[0] == []
    every = [line for step in lines for line in step]
    assert any(line.startswith("A text of ") and "saved as" in line for line in every)
    stubbed = f"longer than {STUB_OVER_CHARS:,} characters are shown as stubs."
    assert any(line.endswith(stubbed) for line in every)
    assert any(line.endswith("is shown as a summary.") for line in every)
    for step in lines:
        for line in step:
            assert line
    found = _found(context, run_id, len(model.requests))
    assert all(line.source == "harness" for line in found.removed)


def two_steps(
    *messages: Inbound, usage: Usage | None = None, spec_texts: tuple[str, ...] = ()
) -> tuple[Loop, ModelByRequest]:
    # One call of a made-up tool, then an answer.
    def reply(request: ModelRequest) -> ScriptedReply:
        if len(request.messages) == 1:
            call = ToolCallPart(id="c1", name="current_time", arguments={})
            return ScriptedReply((call,), "tool_calls", usage)
        return ScriptedReply((TextPart("Noon."),), "end", usage)

    model = ModelByRequest(reply)
    loop = in_memory(model)
    for message in messages:
        accepted = asyncio.run(loop.inbox.accept(message))
        assert not isinstance(accepted, Failure), accepted
    spec = dataclasses.replace(SPEC, system_texts=spec_texts or SPEC.system_texts)
    ended = asyncio.run(run_turn(SESSION, spec, loop.deps))
    assert isinstance(ended, TurnEnd), ended
    return loop, model


def test_each_part_is_marked_with_who_wrote_it() -> None:
    texts = front_texts("You are a made-up helper.", "Answer in one line.", ())
    forwarded = dataclasses.replace(
        inbound("n2", "Made-up forwarded words."), outside=True
    )
    loop, model = two_steps(
        inbound("n1", "What time is it?"), forwarded, spec_texts=texts
    )
    found = _found(_context(loop), _run_of(loop), 2)
    assert _shown(found) == _as_parts(model.requests[1])
    sources = [(part.role, part.text.source) for part in found.parts]
    assert sources == [
        ("system", "harness"),
        ("system", "harness"),
        ("system", "you"),
        # The list of skills, whose lines other people may have written.
        ("system", "outside"),
        ("system", "harness"),
        ("user", "you"),
        ("user", "outside"),
        ("assistant", "model"),
        ("tool", "outside"),
    ]


@pytest.mark.parametrize(("outside", "source"), [(False, "you"), (True, "outside")])
def test_a_message_about_a_fact_from_outside_is_not_marked_as_yours(
    outside: bool, source: str
) -> None:
    fact = AboutThing("fact", "m-0123456789ab", "The shop opens at 9.", outside)
    loop, _ = two_steps(dataclasses.replace(inbound("n1"), about=fact))
    found = _found(_context(loop), _run_of(loop), 1)
    assert found.parts[-1].text.source == source


def test_a_job_s_brief_stays_yours_beside_what_its_last_runs_read() -> None:
    before = CameBefore(told="A page said: free on the 9th.", outside=True)
    loop, _ = two_steps(dataclasses.replace(inbound("n1", "Go."), before=before))
    *_, brief, past = _found(_context(loop), _run_of(loop), 1).parts
    assert (brief.text.text, brief.text.source) == ("Go.", "you")
    assert "free on the 9th" in past.text.text
    assert past.text.source == "outside"


def test_an_answer_you_pressed_is_not_marked_as_yours() -> None:
    pressed = dataclasses.replace(inbound("n1", "Sam Ortiz"), answers="s/1/0/asked")
    loop, _ = two_steps(pressed)
    found = _found(_context(loop), _run_of(loop), 1)
    assert found.parts[-1].text.source == "outside"


def test_a_message_with_answers_you_marked_is_not_marked_as_yours() -> None:
    marked = dataclasses.replace(
        inbound("n1", "And Ana."), answers="s/1/0/asked", picked=("Sam Ortiz",)
    )
    loop, _ = two_steps(marked)
    found = _found(_context(loop), _run_of(loop), 1)
    assert found.parts[-1].text.source == "outside"


def test_a_request_sent_when_the_model_was_named_on_its_own_marks_it_as_ours() -> None:
    texts = ("You are a made-up helper.", "The model answering now is Made-up Tiny.")
    loop, _ = two_steps(inbound("n1", "What time is it?"), spec_texts=texts)
    found = _found(_context(loop), _run_of(loop), 1)
    sources = [part.text.source for part in found.parts]
    assert sources == ["harness", "harness", "you"]


def test_a_part_is_shown_as_cached_when_the_cache_read_reaches_its_end() -> None:
    # The reply says the provider read a few tokens from its cache: about
    # the system text, and not the message after it.
    system = "You are a made-up helper." * 10
    usage = Usage(input_uncached=10, cache_read=1, cache_write=0, output=5)
    loop, model = two_steps(inbound("n1", "Hi."), usage=usage, spec_texts=(system,))
    first = next(e for e in _events(loop) if e.type == "model_request")
    size, estimate = first.payload["size_bytes"], first.payload["estimate"]
    assert isinstance(size, int) and isinstance(estimate, int)
    # A cache read of the tokens of the tools and the first system text, and
    # no more, marks only that text.
    request = model.requests[0]
    front = front_bytes(request.tools, request.system[:1])
    tokens = -(-front * estimate // size)
    usage = Usage(input_uncached=10, cache_read=tokens, cache_write=0, output=5)
    loop, model = two_steps(inbound("n1", "Hi."), usage=usage, spec_texts=(system,))
    found = _found(_context(loop), _run_of(loop), 1)
    cached = [(part.role, part.cached) for part in found.parts]
    assert cached[0] == ("system", True)
    assert all(not flag for _, flag in cached[1:]), cached
    # A reply with no cache read marks nothing.
    loop, model = two_steps(inbound("n1", "Hi."))
    found = _found(_context(loop), _run_of(loop), 2)
    assert not any(part.cached for part in found.parts)


def test_a_long_part_is_cut_and_the_answer_stays_inside_its_room() -> None:
    long = "x" * (TEXT_CHARS + 10)
    loop, _ = two_steps(inbound("n1", long))
    found = _found(_context(loop), _run_of(loop), 1)
    message = found.parts[-1]
    assert message.text.cut and message.text.text == long[:TEXT_CHARS]
    assert not found.parts[0].text.cut
    # Tabs are each marked as a character a reader cannot see, so a few
    # messages of them fill the answer's room, and the later ones are cut
    # to what room is left.
    many = [inbound(f"n{n}", f"{n}" + "\t" * (TEXT_CHARS - 1)) for n in range(1, 9)]
    loop, _ = two_steps(*many)
    found = _found(_context(loop), _run_of(loop), 1)
    size = sum(len(saved_json(to_plain(part))) for part in found.parts)
    assert size <= PARTS_BYTES
    assert len(saved_json(to_plain(found))) < FRAME_BYTES
    assert found.parts[-1].text.cut
    # The system text, then every message.
    assert len(found.parts) == 1 + len(many)


def test_a_step_out_of_range_or_an_unknown_run_is_refused() -> None:
    loop, _ = two_steps(inbound("n1", "Hi."))
    context, run_id = _context(loop), _run_of(loop)
    assert _refused(context, run_id, 0).reason == "bad_request"
    assert _refused(context, run_id, 0).message.text == BAD_STEP
    refused = _refused(context, run_id, 3)
    assert refused.reason == "no_such"
    assert refused.message.text == "This run made 2 model calls."
    refused = _refused(context, "no-such-run", 1)
    assert (refused.reason, refused.message.text) == ("no_such", NO_RUN)


def _copied(
    loop: Loop, change: JsonObject, log: InMemoryEventLog | None = None
) -> InMemoryEventLog:
    # The session's log again, with each request's payload changed.
    requests = sum(1 for event in _events(loop) if event.type == "model_request")
    return _copied_each(loop, [change] * requests, log)


def _copied_each(
    loop: Loop, changes: list[JsonObject], log: InMemoryEventLog | None = None
) -> InMemoryEventLog:
    # The session's log again, with the nth request's payload changed by the
    # nth change.
    log = log or InMemoryEventLog({}, 10_000_000)
    events = _events(loop)
    left = iter(changes)
    added = [
        NewEvent(
            type=event.type,
            v=event.v,
            payload={**event.payload, **next(left)}
            if event.type == "model_request"
            else event.payload,
            at=event.at,
            run_id=event.run_id,
            step=event.step,
            duration_ms=event.duration_ms,
            cause=event.cause,
            # Only a message carries its own id: the log works out the rest
            # from the place, which is the same here.
            event_id=event.event_id if event.type == "user_message" else None,
        )
        for event in events
    ]
    assert not isinstance(asyncio.run(log.append(SESSION, tuple(added), 0)), Failure)
    return log


def test_a_step_saved_before_requests_kept_their_front_says_so() -> None:
    loop, _ = two_steps(inbound("n1", "Hi."))
    log = _copied(loop, {"blobs": []})
    refused = _refused(_context(loop, log), _run_of(loop), 1)
    assert (refused.reason, refused.message.text) == ("no_such", NOT_KEPT)
    log = _copied(loop, {"built_under": None})
    refused = _refused(_context(loop, log), _run_of(loop), 2)
    assert (refused.reason, refused.message.text) == ("no_such", NOT_KEPT)


def test_a_step_whose_text_a_later_request_listed_is_built_again() -> None:
    # The first request's save of its text failed, and the second, under
    # the same hash, saved and listed it.
    loop, _ = two_steps(inbound("n1", "Hi."))
    first = next(e for e in _events(loop) if e.type == "model_request")
    log = _copied_each(loop, [{"blobs": []}, {"blobs": first.payload["blobs"]}])
    found = _sent(_context(loop, log), _run_of(loop), 1)
    assert isinstance(found, records.RecordSentReturns), found


def test_a_step_built_again_to_another_size_is_not_given_as_sent() -> None:
    loop, _ = two_steps(inbound("n1", "Hi."))
    log = _copied(loop, {"size_bytes": 7})
    refused = _refused(_context(loop, log), _run_of(loop), 1)
    assert (refused.reason, refused.message.text) == ("no_such", NOT_THE_SAME)


def test_a_missing_front_blob_is_refused_and_the_service_goes_on() -> None:
    loop, _ = two_steps(inbound("n1", "Hi."))
    context = _context(loop, blobs=InMemoryBlobStore(1_000_000))
    refused = _refused(context, _run_of(loop), 1)
    assert refused.reason == "no_such"
    assert refused.message.text.startswith("What this step was shown under could not")


def test_a_repair_run_s_step_is_built_from_its_own_run_alone() -> None:
    # A job's attempt fails its check; the repair run's model is shown only
    # the repair's brief and the check's message, and the page shows that.
    asked, model, clock = recording()
    loop = in_memory(model, clock)
    check = FakeCheck(
        {
            TIDY.name: HeldCheck(
                SCRIPT_HASH, {"First try.": "fail", "Second try.": "pass"}
            )
        }
    )
    asyncio.run(loop.inbox.accept(job_inbound(ROW, None)))
    turn(loop, check)
    found = settle(ROW, events_of(loop), ())
    assert isinstance(found, Repair)
    asyncio.run(loop.inbox.accept(repair_inbound(ROW, found)))
    turn(loop, check)
    started = [e for e in _events(loop) if e.type == "run_started"]
    repair_run = started[-1].run_id
    assert repair_run is not None and started[-1].payload["trigger"] == "repair"
    sent = _found(_context(loop), repair_run, 1)
    assert _shown(sent) == _as_parts(asked[-1])
    assert sent.removed[0].text.startswith("A repair run: none of the attempt")


class _EarlyHead(InMemoryEventLog):
    """A log whose head is held before the run began, as a read that raced it sees."""

    async def head(self) -> int | Failure:
        return 1


def test_a_run_begun_after_the_place_read_at_is_not_known_yet() -> None:
    loop, _ = two_steps(inbound("n1", "Hi."))
    log = _copied(loop, {}, _EarlyHead({}, 10_000_000))
    refused = _refused(_context(loop, log), _run_of(loop), 1)
    assert (refused.reason, refused.message.text) == ("no_such", NO_RUN)
