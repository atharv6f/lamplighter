"""`record.sent`: what a model was sent at one step of a run, built again from the log.

The request is built from the session's events before it and the text
its history was shown under, which is saved as a blob before each
request. A step saved before that text was kept cannot be built again,
and says so. A private session's text is shown too: this page is read
on this Mac only.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.run_log import log_as_seen
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core import harness_texts
from lamplighter.core.context_build import HistoryRules
from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.link import marked
from lamplighter.core.reply import Reply
from lamplighter.core.sent_request import SentRequest, read_shown_under, sent_request
from lamplighter.core.token_estimate import front_bytes, part_bytes
from lamplighter.core.user_message import is_outside, shown_text
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    BlobHandle,
    Event,
    Failure,
    ImagePart,
    JsonObject,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    from_plain,
    from_stored,
    is_hash,
    output_id,
    saved_json,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import FRAME_BYTES, TEXT_CHARS, Refusal, refusal

# The most bytes the parts may take in one answer. The rest of the frame
# holds the other fields with room to spare.
PARTS_BYTES = FRAME_BYTES // 2

NO_RUN = "No run has that id."
BAD_STEP = "step: must be 1 or more."
NO_STEP = "This run made {count} model calls."
NOT_KEPT = (
    "What this step was shown under was not kept: it was saved before"
    " requests kept it, or keeping it failed. So it cannot be built again."
)
NOT_READ = "What this step was shown under could not be read: {why}"
NOT_BUILT = "This step cannot be built again: {why}"
NOT_THE_SAME = (
    "This step cannot be built again as it was sent: built now, it has"
    " another size, so the code that builds requests has changed since."
)


async def record_sent(
    context: LinkContext, params: records.RecordSentParams
) -> records.RecordSentReturns | Refusal | Failure:
    """Give the request of the run's `step`th model call, a summary call included.

    Each part is one text of the request in order, marked with who wrote
    it. A part longer than a text sent whole, or past the answer's room,
    is cut and says so.
    """
    found = await step_sent(context, params.run, params.step)
    if isinstance(found, Refusal | Failure):
        return found
    events, asked, sent = found.events, found.asked, found.sent
    before = [event for event in events if event.seq < asked.seq]
    return records.RecordSentReturns(
        model=_model(asked.payload),
        parts=_parts(sent, before, asked, _cache_read(events, asked)),
        tools=tuple(tool.name for tool in sent.front.tools),
        removed=tuple(marked(line, "harness") for line in _removed(sent)),
        config=_config(events, asked),
        at_pos=found.head,
    )


@dataclass(frozen=True)
class StepSent:
    """One model call of a run as it was sent, built again from the log.

    `events` are its session's, up to `head`; `asked` is the call's request
    event, and `sent` the request it sent.
    """

    events: Sequence[Event]
    asked: Event
    sent: SentRequest
    head: int


async def step_sent(
    context: LinkContext, run_id: str, step: int
) -> StepSent | Refusal | Failure:
    """Build the run's `step`th model call again, or say why it cannot be.

    It is given only when built again it has the size it had when sent, so
    what is shown, or sent again, is what was sent.
    """
    if step < 1:
        return refusal("bad_request", BAD_STEP)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    session_id = await context.log.session_of_run(run_id)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", NO_RUN)
    # A re-run's steps are built from what its turn saw, the first run's
    # past included.
    events = await log_as_seen(context.log, session_id)
    if isinstance(events, Failure):
        return events
    events = [event for event in events if event.pos <= head]
    asked = [
        event
        for event in events
        if event.run_id == run_id and event.type in (MODEL_REQUEST, COMPACTION_REQUEST)
    ]
    if not any(e.type == RUN_STARTED and e.run_id == run_id for e in events):
        return refusal("no_such", NO_RUN)
    if step > len(asked):
        return refusal("no_such", NO_STEP.format(count=len(asked)))
    sent = await _sent_at(context, events, asked[step - 1])
    if isinstance(sent, Refusal):
        return sent
    return StepSent(events, asked[step - 1], sent, head)


async def _sent_at(
    context: LinkContext, events: Sequence[Event], asked: Event
) -> SentRequest | Refusal:
    before = [event for event in events if event.seq < asked.seq]
    handle = _shown_handle(events, asked)
    if handle is None:
        return refusal("no_such", NOT_KEPT)
    data = await context.own.get(RunRecordParts).blobs.get(handle)
    # A blob that is missing or damaged is a fact about this store, not a
    # fault of the service, so it is said and the service goes on.
    if isinstance(data, Failure):
        return refusal("no_such", NOT_READ.format(why=data.message))
    shown = read_shown_under(data)
    if shown is None:
        return refusal("no_such", NOT_READ.format(why="it is not the text saved."))
    sent = sent_request(before, asked, shown)
    if isinstance(sent, Failure):
        return refusal("no_such", NOT_BUILT.format(why=sent.message))
    if sent is None:
        return refusal("no_such", NOT_THE_SAME)
    return sent


def _shown_handle(events: Sequence[Event], asked: Event) -> BlobHandle | None:
    # The first request of the session under a hash that saved its text
    # lists the blob's handle. When an earlier save failed, that is a
    # later request, so every event of the session is looked at: the blob
    # is named by the hash, so any listing of it holds the same text.
    under = asked.payload.get("built_under")
    if not isinstance(under, str) or not is_hash(under):
        return None
    for event in events:
        listed = event.payload.get("blobs")
        if not isinstance(listed, list):
            continue
        for item in listed:
            try:
                handle = from_plain(BlobHandle, item)
            except ValueError:
                continue
            if handle.sha256 == under:
                return handle
    return None


def _model(payload: JsonObject) -> str:
    model = payload.get("model")
    if isinstance(model, str):
        return model
    name = payload.get("model_name")
    return name if isinstance(name, str) else "unknown"


def _config(events: Sequence[Event], asked: Event) -> str:
    started = next(
        (e for e in events if e.type == RUN_STARTED and e.run_id == asked.run_id),
        None,
    )
    found = None if started is None else started.payload.get("config_id")
    return found if isinstance(found, str) else "unknown"


def _cache_read(events: Sequence[Event], asked: Event) -> int:
    # The tokens the provider read from its cache, from the reply to this
    # request: a `model_response`, or for a summary its `compaction`.
    for event in events:
        if event.cause == asked.event_id and event.type in (MODEL_RESPONSE, COMPACTION):
            try:
                usage = from_stored(Reply, event.payload).usage
            except ValueError:
                return 0
            return 0 if usage is None else usage.cache_read or 0
    return 0


def _parts(
    sent: SentRequest, before: Sequence[Event], asked: Event, cache_read: int
) -> tuple[records.SentPart, ...]:
    yours = _your_texts(before)
    found: list[tuple[str, str, records.TextSource, int]] = []
    # The tools come first in what a provider reads, so a cache holds them
    # before any text.
    passed = front_bytes(sent.front.tools, ())
    for place, text in enumerate(sent.front.system):
        passed += front_bytes((), (text,))
        found.append(("system", text, _system_source(place, text), passed))
    for message in sent.messages:
        for part in message.parts:
            passed += part_bytes(part)
            role, text, source = _part_text(message.role, part, yours)
            found.append((role, text, source, passed))
    cached = _cached_upto(asked, cache_read)
    # Every part is shown, each at least as an empty cut text, so the room
    # each text may take leaves that much for every part after it.
    least = [_size(_cut(role, "", source, False)) for role, _, source, _ in found]
    after = sum(least)
    room = PARTS_BYTES
    parts: list[records.SentPart] = []
    for (role, text, source, upto), empty in zip(found, least, strict=True):
        after -= empty
        part = _fitted(role, text, source, upto <= cached, room - after)
        room -= _size(part)
        parts.append(part)
    return tuple(parts)


def _cached_upto(asked: Event, cache_read: int) -> int:
    # The bytes the cache's tokens stand for, at the request's own rate of
    # its estimate to its size. A part is shown as read from the cache when
    # it ends inside them. It is an estimate: the provider counts tokens.
    size, estimate = asked.payload.get("size_bytes"), asked.payload.get("estimate")
    if not isinstance(size, int) or not isinstance(estimate, int) or estimate < 1:
        return 0
    return cache_read * size // estimate


def _system_source(place: int, text: str) -> records.TextSource:
    # The system prompt and the harness's own texts are the harness's.
    # Your standing instructions are yours. The skills index and the
    # memory index hold texts others wrote, so they are shown as outside.
    if place == 0 or text in (
        harness_texts.AUTHORITY_ORDER,
        harness_texts.ABOUT_LAMPLIGHTER,
    ):
        return "harness"
    if text.startswith("<standing_instructions>\n"):
        return "you"
    return "outside"


def _your_texts(before: Sequence[Event]) -> frozenset[str]:
    # The texts of your own messages, as the model is shown them.
    found: set[str] = set()
    for event in before:
        if event.type != USER_MESSAGE or is_outside(event.payload):
            continue
        try:
            found.add(shown_text(event.payload))
        except ValueError:
            continue
    return frozenset(found)


def _shown_words(shown: TextPart | ImagePart) -> str:
    if isinstance(shown, TextPart):
        return shown.text
    size = f"{shown.width} by {shown.height} pixels"
    return f"[image, {size}, sha256 {shown.handle.sha256}]"


def _part_text(
    role: str, part: Part, yours: frozenset[str]
) -> tuple[str, str, records.TextSource]:
    match part:
        case ToolResultPart():
            texts = [part.text, *(_shown_words(shown) for shown in part.images)]
            return ("tool", "\n".join(texts), "outside")
        case ImagePart():
            return ("user", _shown_words(part), "outside")
        case ToolCallPart():
            # Arguments that did not parse were sent as their raw text.
            given = part.raw_arguments if part.arguments is None else part.arguments
            call: JsonObject = {
                "call": part.name,
                "id": part.id,
                "arguments": given,
            }
            return ("assistant", json.dumps(call, ensure_ascii=False), "model")
        case ReasoningPart():
            return ("assistant", part.text, "model")
        case TextPart():
            if role == "assistant":
                return ("assistant", part.text, "model")
            # A text on your side is yours only when it is one of your
            # messages as it was shown. Any other, such as a note, a
            # summary or a pinned part, may hold text others wrote, so it
            # is shown as the least trusted.
            return ("user", part.text, "you" if part.text in yours else "outside")


def _fitted(
    role: str, text: str, source: records.TextSource, cached: bool, room: int
) -> records.SentPart:
    whole = records.SentPart(role=role, text=marked(text, source), cached=cached)
    if len(text) <= TEXT_CHARS and _size(whole) <= room:
        return whole
    # The longest start of the text that fits, found by halving.
    low, high = 0, min(len(text), TEXT_CHARS)
    while low < high:
        middle = (low + high + 1) // 2
        if _size(_cut(role, text[:middle], source, cached)) <= room:
            low = middle
        else:
            high = middle - 1
    return _cut(role, text[:low], source, cached)


def _cut(
    role: str, text: str, source: records.TextSource, cached: bool
) -> records.SentPart:
    shown = replace(marked(text, source), cut=True)
    return records.SentPart(role=role, text=shown, cached=cached)


def _size(part: records.SentPart) -> int:
    return len(saved_json(to_plain(part)))


def _removed(sent: SentRequest) -> list[str]:
    """Give one line for each way the history was shortened for this request."""
    rules: HistoryRules = sent.rules
    found = rules.reductions
    lines: list[str] = []
    if rules.repair is not None:
        lines.append(
            "A repair run: none of the attempt it repairs is shown, only the"
            " check's message and its evidence."
        )
    if found.summary is not None:
        lines.append(f"Everything before event {found.cut} is shown as a summary.")
    if rules.start > found.cut:
        lines.append(
            f"Everything before event {rules.start} is left out, so the summary"
            " request fits."
        )
    if found.trim_upto > 0:
        lines.append(_trim_line(found.trim_upto, rules.stub_over))
    if rules.cut_yours:
        lines.append("Messages of yours longer than a result's share are cut to it.")
    for named in sent.history.named:
        lines.append(
            f"A text of {len(named.text):,} characters is shown shorter; all of it"
            f" is saved as {output_id(named.handle)}."
        )
    return lines


def _trim_line(upto: int, stub_over: int | None) -> str:
    if stub_over is None:
        return f"Every tool result before event {upto} is shown as a stub."
    return (
        f"Tool results before event {upto} longer than {stub_over:,} characters"
        " are shown as stubs."
    )
