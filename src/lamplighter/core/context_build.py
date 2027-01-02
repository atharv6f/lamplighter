"""Builds the request a model call reads, from the session's events and the front. Pure.

No clock, no store, no network and no random number: the same events,
front, settings, model and limit always give the same request, byte for
byte. The history is rebuilt by the transcript's rules, with the reductions in
force on top: the summary message, the stubs of a trim, the cut of a
result too large for its share, and a reply's reasoning only in a request
that starts with the whole of the one it answered, since the provider
signs reasoning with what came before it.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.core import harness_texts
from lamplighter.core.account_calls import as_model_called
from lamplighter.core.account_picks import picks_by_reply
from lamplighter.core.answer_style import StyleNotes, style_notes, with_style
from lamplighter.core.cache_hints import hints_for, worth_keeping
from lamplighter.core.changed_call import changed_note
from lamplighter.core.connector_grant import opening_results
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.event_types import (
    EFFECTS_UNDONE,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    READ_VERSION,
    REPLY_SENT_BACK,
    SIGNED_IN_AGAIN,
    TOOL_RESULT,
)
from lamplighter.core.pinned import pinned_images, pinned_text
from lamplighter.core.prompt_front import Front
from lamplighter.core.reductions import Reductions, reductions_in_force
from lamplighter.core.refusal_rule import notes_hold_after
from lamplighter.core.repair_context import RepairShown
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import (
    as_sent_back,
    is_cut,
    is_empty,
    is_stopped,
    is_whole,
    text_sent_back,
    tool_calls,
)
from lamplighter.core.result_fit import fit
from lamplighter.core.result_share import result_levels
from lamplighter.core.route_table import NamedModel
from lamplighter.core.screen_note import hit_results, with_screen_note
from lamplighter.core.sent_back import sent_back_note
from lamplighter.core.session_files import with_files_left_out
from lamplighter.core.session_front import shared_texts
from lamplighter.core.session_images import FirstNumbers, first_numbers, images_of
from lamplighter.core.session_links import with_links_left_out
from lamplighter.core.sign_in_wait import signed_in_note
from lamplighter.core.skill_loads import LOAD_SKILL
from lamplighter.core.token_estimate import (
    estimate,
    find_anchor,
    fixed_rate,
    front_bytes,
    messages_bytes,
    part_bytes,
    tokens_at,
)
from lamplighter.core.tool_step import SAVED_TEXT
from lamplighter.core.undo_note import undone_note
from lamplighter.core.user_message import (
    is_forwarded,
    shown_message,
    shown_text,
)
from lamplighter.core.work_log import work_log
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    BlobHandle,
    CacheHint,
    Event,
    Failure,
    ImagePart,
    Message,
    ModelRequest,
    Part,
    ReasoningPart,
    TextPart,
    ToolResultPart,
    from_stored,
    output_id,
    to_plain,
)

_SOURCE = "context_build"
# A result this long or shorter is never trimmed: its stub would save little.
STUB_OVER_CHARS = 500
# The characters kept from a cut's cap for the note and the cut mark.
_NOTE_CHARS = 300
# The tools whose results hold a skill's instructions, which a run works by to its
# end, so they are never trimmed.
_SKILL_TEXTS = (LOAD_SKILL, "change_skill")
# The media type of the text a request's history is shown under.
SHOWN_UNDER = "application/json"


@dataclass(frozen=True, slots=True)
class NamedText:
    """A text that a request names by the id of its blob, and that blob's handle."""

    handle: BlobHandle
    text: str


@dataclass(frozen=True, slots=True)
class History:
    """The messages a request shows of the log, before its front and its model's marks.

    `named` are the texts its stubs and cuts name, each to be saved as a
    blob before it is sent. `places` are the seqs of the places for a cut
    in the events it was built from, and `sizes` the bytes each event added
    to it, by seq. `extends_after` is the seq after which a request it
    extends was saved, as `_extends_after` gives it, or None for a summary
    request, which extends none.
    """

    messages: tuple[Message, ...]
    named: tuple[NamedText, ...]
    places: tuple[int, ...]
    sizes: tuple[tuple[int, int], ...]
    extends_after: int | None


@dataclass(frozen=True, slots=True)
class Built:
    """A request as the builder gives it, before the step adds its own settings.

    `shown` is the text its history is shown under, named by its hash,
    which is saved as a blob before the request, so the request can be
    built again from the log as it was sent. `size_bytes` is its size by
    `token_estimate`'s rules, and `estimate` its tokens by the session's
    own counts. `named`, `places` and `sizes` are the history's.
    """

    front: Front
    shown: NamedText
    messages: tuple[Message, ...]
    cache_hints: tuple[CacheHint, ...]
    size_bytes: int
    estimate: int
    named: tuple[NamedText, ...]
    places: tuple[int, ...]
    sizes: tuple[tuple[int, int], ...]

    @property
    def built_under(self) -> str:
        """Give the hash of what the history is shown under, saved on the request."""
        return self.shown.handle.sha256

    def request(self, max_output: int, deadline_ms: int, retries: int) -> ModelRequest:
        """Give the model request, with the step's output, deadline and retries."""
        return ModelRequest(
            system=self.front.system,
            messages=self.messages,
            tools=self.front.tools,
            max_output=max_output,
            cache_hints=self.cache_hints,
            deadline_ms=deadline_ms,
            retries=retries,
        )


@dataclass(frozen=True, slots=True)
class HistoryRules:
    """How the history is shown: the reductions, and what the plan changes of them.

    Events with a seq below `start` add nothing; it is at least the cut in
    force. A result below the trim's reach is stubbed when it is longer
    than `stub_over` characters, is not an unknown outcome and answers
    neither `load_skill` nor the opening of an account; with `stub_over` None
    every result is stubbed.
    With `cut_yours` a message of yours over a result's share is cut as a
    result is, and the text of its files and linked chats is left out.
    `repair` is what a repair run is shown of the attempt it repairs, or None
    for any other run.
    """

    reductions: Reductions
    start: int
    stub_over: int | None = STUB_OVER_CHARS
    cut_yours: bool = False
    repair: RepairShown | None = None


def rules_in_force(events: Sequence[Event]) -> HistoryRules:
    """Give the rules the log holds, with which the step's request is built."""
    found = reductions_in_force(events)
    return HistoryRules(found, found.cut)


def room_of(front: Front, context: ContextSettings, limit: int) -> int:
    """Give what the history may hold: the limit less the front at the fixed rate.

    It is never under a quarter of the limit. The fixed rate can take the
    front for twice its real size, and a job that has several accounts'
    tools would then be shown none of what it reads. No request rests on
    the room for its size: the plan holds each one to the limit.
    """
    fixed = fixed_rate(context.estimate_bytes_per_token)
    left = limit - tokens_at(fixed, front_bytes(front.tools, front.system))
    return max(left, limit // 4)


def built_under(front: Front, context: ContextSettings, limit: int) -> str:
    """Give a hash of what the history is shown under, saved on each request.

    The front, the settings and the limit decide every cut, stub and
    pinned text of the messages. The provider signs a reply's reasoning
    with all that came before it, so the builder sends that reasoning back
    only under the same hash.
    """
    return shown_under(front, context, limit).handle.sha256


def shown_under(front: Front, context: ContextSettings, limit: int) -> NamedText:
    """Give the text the history is shown under, as one JSON object, named by its hash.

    It holds the front, the settings and the limit, written one way only: in
    their order, since a tool's fields are sent in theirs, and with no
    spaces. Its hash is `built_under`, so a request saved with that hash
    names the blob that holds this text.
    """
    shown = {"front": to_plain(front), "context": to_plain(context), "limit": limit}
    plain = json.dumps(shown, ensure_ascii=False, separators=(",", ":"))
    data = plain.encode("utf-8")
    handle = BlobHandle(hashlib.sha256(data).hexdigest(), len(data), SHOWN_UNDER)
    return NamedText(handle, plain)


def summary_share(front: Front, context: ContextSettings, limit: int) -> int:
    """Give the tokens a summary may take: an eighth of the room, or the cap."""
    return min(context.summary_max_output, room_of(front, context, limit) // 8)


def summary_words(front: Front, context: ContextSettings, limit: int) -> int:
    """Give the words a summary is asked to stay under.

    The share is counted at the fixed rate and eight bytes a word, which
    most text is under, so a summary that keeps to them stays inside it.
    """
    share = summary_share(front, context, limit)
    return share * context.estimate_bytes_per_token // 8


def build_request(
    events: Sequence[Event],
    front: Front,
    context: ContextSettings,
    model: NamedModel,
    limit: int,
) -> Built | Failure:
    """Give the request for the next call of `model`, with the reductions in force.

    Gives `needs_user` for an event type or version this code cannot read,
    and `fatal` for a payload that does not fit its type or a tool result
    whose call is not in the reply before it, as `rebuild_messages` does.
    """
    try:
        rules = rules_in_force(events)
    except ValueError:
        return _does_not_fit("A reduction event of the session")
    return build_with(events, front, context, model, limit, rules)


def build_with(
    events: Sequence[Event],
    front: Front,
    context: ContextSettings,
    model: NamedModel,
    limit: int,
    rules: HistoryRules,
) -> Built | Failure:
    """Give the request with the history shown by `rules`, as `build_request` does."""
    history = history_of(events, front, context, limit, rules)
    if isinstance(history, Failure):
        return history
    shown = shown_under(front, context, limit)
    return _built(events, front, shown, context, model, history)


def history_of(
    events: Sequence[Event],
    front: Front,
    context: ContextSettings,
    limit: int,
    rules: HistoryRules,
) -> History | Failure:
    """Give the history a step's request shows by `rules`, as `build_with` builds it.

    The model is not needed: it changes the request's cache marks and
    estimate, never its messages.
    """
    extends_after = _extends_after(events, built_under(front, context, limit), rules)
    walk = _Walk(events, events, front, context, limit, rules, extends_after)
    failed = walk.run()
    if failed is not None:
        return failed
    return walk.history(tuple(walk.messages), extends_after)


def summary_request(
    events: Sequence[Event],
    front: Front,
    context: ContextSettings,
    model: NamedModel,
    limit: int,
    rules: HistoryRules,
    cut: int,
) -> Built | Failure:
    """Give the request for a summary of the history below `cut`, shown by `rules`.

    The history is shortened by the same rules as the step's request, with
    no reply keeping its reasoning, then written out as one log in a
    single user message, under the summarizer's own system text and with
    no tools. The line that asks for at most
    `summary_words` words, then `SUMMARY_INSTRUCTION`, follow the log in
    that message. Its size is counted as it is sent.
    """
    history = summary_history(events, front, context, limit, rules, cut)
    if isinstance(history, Failure):
        return history
    shown = shown_under(front, context, limit)
    # The anchor is read from the whole log, as for the step's request. A
    # summary request extends no request, so only the session's rate is read.
    built = _built(events, SUMMARIZER_FRONT, shown, context, model, history)
    # No later request starts as this one does, so marking it for the cache
    # would only pay the higher price of a cache write.
    return replace(built, cache_hints=())


# What a summary request is sent under: the summarizer's own system text, and
# no tools.
SUMMARIZER_FRONT = Front(tools=(), system=(harness_texts.SUMMARIZER_SYSTEM,))


def summary_history(
    events: Sequence[Event],
    front: Front,
    context: ContextSettings,
    limit: int,
    rules: HistoryRules,
    cut: int,
) -> History | Failure:
    """Give the one message a summary request for the history below `cut` sends.

    It is built as `summary_request` builds it, and extends no request.
    """
    below = [event for event in events if event.seq < cut]
    # The log leaves reasoning out, so the walk keeps none either, and what
    # it measures as it shortens the history is what the log will hold.
    walk = _Walk(below, events, front, context, limit, rules, extends_after=cut)
    failed = walk.run()
    if failed is not None:
        return failed
    words = summary_words(front, context, limit)
    log = f"{harness_texts.WORK_LOG_LINE}\n\n{work_log(walk.messages)}"
    asked = Message(
        "user",
        (
            TextPart(log),
            TextPart(harness_texts.summary_length(words)),
            TextPart(harness_texts.SUMMARY_INSTRUCTION),
        ),
    )
    return walk.history((asked,), None)


def _extends_after(events: Sequence[Event], under: str, rules: HistoryRules) -> int:
    # A step's request extends every step's request since the newest
    # reduction it is built with, across runs too. A repair's requests
    # start at the repair and hold what it was told of the attempt, so no
    # request of a later run extends them. And it extends no request built
    # under another hash, or saved before the hash was.
    after = rules.reductions.newest
    if rules.repair is None:
        after = max(after, _last_repair_request(events))
    other = (
        event.seq
        for event in reversed(events)
        if event.type == MODEL_REQUEST and event.payload.get("built_under") != under
    )
    return max(after, next(other, 0))


def _last_repair_request(events: Sequence[Event]) -> int:
    # The seq of the newest request a repair run made, or 0 with none.
    repairs = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") == "repair"
    }
    asked = (
        event.seq
        for event in reversed(events)
        if event.type == MODEL_REQUEST and event.run_id in repairs
    )
    return next(asked, 0)


def _built(
    events: Sequence[Event],
    front: Front,
    shown: NamedText,
    context: ContextSettings,
    model: NamedModel,
    history: History,
) -> Built:
    messages = history.messages
    hints = _hints(events, front, model, len(messages))
    size = front_bytes(front.tools, front.system) + messages_bytes(messages)
    anchor = find_anchor(events, model.name, history.extends_after)
    fixed = fixed_rate(context.estimate_bytes_per_token)
    return Built(
        front=front,
        shown=shown,
        messages=messages,
        cache_hints=hints,
        size_bytes=size,
        estimate=estimate(size, anchor, fixed),
        named=history.named,
        places=history.places,
        sizes=history.sizes,
    )


def _hints(
    events: Sequence[Event], front: Front, model: NamedModel, message_count: int
) -> tuple[CacheHint, ...]:
    # A model with no price for the hour is not asked for it: its cost could
    # not be told.
    priced = model.prices is not None and model.prices.cache_write_hour is not None
    kept_for = worth_keeping(events) if priced else ("five_minutes", "five_minutes")
    system = (shared_texts(front, events, model), len(front.system))
    return hints_for(model.profile.cache_hints, system, message_count, kept_for)


class _Walk:
    # One walk over the events, oldest first, as `rebuild_messages` makes
    # it: the user side parts between two replies join into one message,
    # tool results first and texts after.

    def __init__(
        self,
        events: Sequence[Event],
        whole: Sequence[Event],
        front: Front,
        context: ContextSettings,
        limit: int,
        rules: HistoryRules,
        extends_after: int,
    ) -> None:
        self.events = events
        # A reply keeps its reasoning only when the request it answered was
        # saved after this seq.
        self.extends_after = extends_after
        self.asked_at = {
            event.event_id: event.seq for event in whole if event.type == MODEL_REQUEST
        }
        # The pinned part reads the whole log, so a summary request shows
        # the summary message as the step's request does.
        self.whole = whole
        self.tools = front.tools
        self.picks = picks_by_reply(whole)
        self.context = context
        self.rules = rules
        self.fixed = fixed_rate(context.estimate_bytes_per_token)
        self.room = room_of(front, context, limit)
        self.cap_tokens = self.room * context.result_permille // 1_000
        # The answers that describe an account's tools. The room for them was
        # checked as the account was opened, so none is cut.
        self.openings = opening_results(whole)
        self.levels = result_levels(events, self.fixed, self.cap_tokens, self.openings)
        # What each result of the newest whole reply may keep. Set at each
        # whole reply, from the levels of all its results together.
        self.result_cap = self.cap_tokens
        # What the images of its results may still take together, beside
        # their texts.
        self.image_room = self.cap_tokens
        self.messages: list[Message] = []
        self.results: list[Part] = []
        self.texts: list[Part] = []
        self.named: dict[str, NamedText] = {}
        self.places: list[int] = []
        self.sizes: list[tuple[int, int]] = []
        # The calls of the newest whole reply with no result yet, as pairs
        # of id and tool name, in the reply's order. Two calls may share an
        # id, and a result answers the first open one with its id.
        self.open: list[tuple[str, str]] = []
        self.after_start = False
        # The results the screen found aimed at an agent, by seq. The note
        # is added here and never saved, so the log's text, and the repeat
        # rule that compares it, stay as the tool gave them.
        self.hits = hit_results(whole)
        self.notes_hold_after = notes_hold_after(whole)
        # The numbers of the first image and file of each message, by seq.
        # Counted over the whole log, so no reduction gives one a new number.
        self.numbers: Mapping[int, FirstNumbers] = {}
        self.styles = StyleNotes("", {})

    def run(self) -> Failure | None:
        # Every event is checked first, since the pinned part reads events
        # the walk does not.
        for event in self.whole:
            if READ_VERSION.get(event.type) != event.v:
                return Failure(
                    kind="needs_user",
                    effect="none",
                    message=f"This code cannot read a {event.type} event at version"
                    f" {event.v}, at seq {event.seq}.",
                    source=_SOURCE,
                )
        try:
            self.numbers = first_numbers(self.whole)
            self.styles = style_notes(self.whole, self.rules.start)
        except ValueError:
            return _does_not_fit("What is saved with a message")
        if self.rules.reductions.summary is not None:
            try:
                self.texts.extend(self._summary_message())
            except ValueError:
                return _does_not_fit("An event below the summary's cut")
        for event in self.events:
            if event.seq < self.rules.start:
                continue
            try:
                self._add(event)
            except ValueError:
                return _does_not_fit(f"The {event.type} event at seq {event.seq}")
        if self.open:
            return _does_not_fit("A tool call with no result")
        self._close_user_side()
        return None

    def history(
        self, messages: tuple[Message, ...], extends_after: int | None
    ) -> History:
        """Give what the walk found, with `messages` as the history's."""
        return History(
            messages=messages,
            named=tuple(self.named.values()),
            places=tuple(self.places),
            sizes=tuple(self.sizes),
            extends_after=extends_after,
        )

    def _summary_message(self) -> tuple[Part, ...]:
        found = self.rules.reductions
        summary = found.summary or ""
        if found.tainted:
            summary = json.dumps(
                {"from": "summary", "outside_text": summary}, ensure_ascii=False
            )
        most = self.room * self.context.pinned_user_permille // 1_000
        # Chosen from the log as it was at the compaction, so the message is
        # the same in every request until the next one. Chosen again at each
        # new run, it could differ, and everything after it would then be
        # sent at the full price and without its reasoning.
        then = [event for event in self.whole if event.seq < found.compacted]
        pinned = pinned_text(then, found.cut, most, self.fixed)
        images = pinned_images(then, found.cut, most, self.fixed)
        if images:
            images = (*images, TextPart(harness_texts.IMAGE_WORDS_NOTE))
        repair = self.rules.repair
        if repair is not None:
            # The evidence stays in every request of the repair, after any
            # compaction, so the model never loses what it must fix.
            pinned = f"{pinned}\n{repair.evidence}" if pinned else repair.evidence
        text = f"{harness_texts.SUMMARY_NOTE}\n<summary>\n{summary}\n</summary>"
        text = f"{text}\n{pinned}" if pinned else text
        if self.styles.after_summary:
            text = f"{text}\n\n{self.styles.after_summary}"
        return (*images, TextPart(text))

    def _add(self, event: Event) -> None:
        # A place for a cut is a whole reply, or the first message of a run,
        # and never while a call is open, so no call is ever on one side of
        # a cut and its result on the other.
        added: list[Part] = []
        place = False
        if event.type == USER_MESSAGE:
            added.extend(self._message(event))
            place = self.after_start and not self.open
        elif event.type == TOOL_RESULT:
            added.append(self._result(event))
        elif event.type == MODEL_RESPONSE:
            added, place = self._reply(event)
        else:
            added.extend(_harness_note(event))
        if place:
            self.places.append(event.seq)
        self.after_start = event.type == RUN_STARTED
        self.sizes.append((event.seq, sum(part_bytes(part) for part in added)))
        if event.type == MODEL_RESPONSE:
            return
        for part in added:
            if isinstance(part, ToolResultPart):
                self.results.append(part)
            else:
                self.texts.append(part)

    def _reply(self, event: Event) -> tuple[list[Part], bool]:
        reply = from_stored(Reply, event.payload)
        if is_stopped(reply):
            # So the model can go on from the words you read, if you ask it to.
            self._close_user_side()
            words = text_sent_back(reply.message)
            self.messages.append(words)
            return list(words.parts), False
        if is_whole(reply):
            if self.open:
                raise ValueError("a reply follows a call with no result")
            self.open = [(call.id, call.name) for call in tool_calls(reply)]
            self.result_cap = self.levels.get(event.seq, self.cap_tokens)
            self.image_room = self.cap_tokens
            self._close_user_side()
            message = as_model_called(
                as_sent_back(reply.message), self.tools, self.picks.get(event.seq, {})
            )
            # A reply whose request is not in the log answered something
            # unknown, so it goes back with no reasoning.
            asked_at = self.asked_at.get(event.cause or "", 0)
            if asked_at <= self.extends_after:
                kept = (p for p in message.parts if not isinstance(p, ReasoningPart))
                message = Message(message.role, tuple(kept))
            self.messages.append(message)
            if is_cut(reply):
                # The model is asked again after a cut, so it is told why.
                self.texts.append(TextPart(harness_texts.CUT_REPLY_NOTE))
            return list(message.parts), True
        if is_empty(reply):
            # The empty reply is never sent back, so its note joins the user
            # message that the empty reply answered.
            text = (
                harness_texts.CUT_REPLY_NOTE
                if is_cut(reply)
                else harness_texts.EMPTY_REPLY_NOTE
            )
            note = TextPart(text)
            self.texts.append(note)
            return [note], False
        return [], False

    def _result(self, event: Event) -> ToolResultPart:
        part = from_stored(ToolResultPart, event.payload)
        place = next(
            (
                at
                for at, (call_id, _) in enumerate(self.open)
                if call_id == part.call_id
            ),
            None,
        )
        if place is None:
            raise ValueError("a tool result whose call is not in the reply before it")
        _, name = self.open.pop(place)
        trimmed = event.seq < self.rules.reductions.trim_upto
        part = replace(part, images=self._images(event, trimmed))
        if trimmed and self._stubbed(event, name, part.text):
            named = self._name(part.text)
            text = harness_texts.stub(name, len(part.text), output_id(named.handle))
            return replace(part, text=_with_your_changes(text, event))
        tainted = event.payload.get("tainted") is True
        text = part.text
        if event.seq < self.notes_hold_after:
            text = harness_texts.without_refusals_note(text)
        if event.seq not in self.openings:
            text = self._within_share(text, tainted, self.result_cap)
        if event.seq in self.hits:
            # After the wrapper, a warning and any cut. A stub has
            # none, since the text it is about is not in the prompt.
            text = with_screen_note(text)
        return replace(part, text=_with_your_changes(text, event))

    def _images(self, event: Event, trimmed: bool) -> tuple[TextPart | ImagePart, ...]:
        # An image that is not shown keeps its label, so its number stays
        # known and the model can ask for it again.
        shown: list[TextPart | ImagePart] = []
        images = images_of(event.payload)
        for number, image in enumerate(images, self.numbers[event.seq].image):
            named = (number, image.width, image.height)
            tokens = tokens_at(self.fixed, part_bytes(image))
            if trimmed:
                shown.append(TextPart(harness_texts.image_taken_out(*named)))
            elif tokens > self.image_room:
                shown.append(TextPart(harness_texts.image_not_shown(*named)))
            else:
                self.image_room -= tokens
                shown.extend((TextPart(harness_texts.image_label(*named)), image))
        if any(isinstance(part, ImagePart) for part in shown):
            shown.append(TextPart(harness_texts.IMAGE_WORDS_NOTE))
        return tuple(shown)

    def _stubbed(self, event: Event, name: str, text: str) -> bool:
        over = self.rules.stub_over
        if over is None:
            return True
        unsettled = event.payload.get("harness") in harness_texts.UNSETTLED_REASONS
        kept = name in _SKILL_TEXTS or event.seq in self.openings
        return len(text) > over and not unsettled and not kept

    def _message(self, event: Event) -> list[Part]:
        # A repair's first message is followed by what it is told of the
        # attempt it repairs, on the same side, before the model's turn.
        yours = with_style(self.styles.by_seq.get(event.seq), self._yours(event))
        payload = event.payload
        if self.rules.cut_yours:
            payload = with_links_left_out(with_files_left_out(payload))
        parts: list[Part] = [*shown_message(payload, yours, self.numbers[event.seq])]
        repair = self.rules.repair
        if repair is not None and event.seq == repair.first_message:
            parts.append(TextPart(repair.check_message))
        return parts

    def _yours(self, event: Event) -> str:
        text = shown_text(event.payload)
        if not self.rules.cut_yours:
            return text
        return self._within_share(text, is_forwarded(event.payload), self.cap_tokens)

    def _within_share(self, text: str, wrapped: bool, cap_tokens: int) -> str:
        # The cap is at the fixed rate and the text's own bytes per
        # character, so the same text is cut at the same place at every step.
        size = len(text.encode("utf-8"))
        if tokens_at(self.fixed, size) <= cap_tokens:
            return text
        inner, wrapper, warned = unwrapped(text) if wrapped else (text, None, "")
        cap_bytes = cap_tokens * self.context.estimate_bytes_per_token
        inner_size = max(1, len(inner.encode("utf-8")))
        cut = fit(inner, max(0, cap_bytes * len(inner) // inner_size - _NOTE_CHARS))
        if cut is None:
            return text
        named = self._name(text)
        note = harness_texts.saved_note(len(text), cut.dropped, output_id(named.handle))
        if wrapper is None:
            return f"{cut.shown}\n\n{note}"
        old = wrapper.get("note")
        wrapper["outside_text"] = cut.shown
        wrapper["note"] = f"{old}\n\n{note}" if isinstance(old, str) else note
        return json.dumps(wrapper, ensure_ascii=False) + warned

    def _name(self, text: str) -> NamedText:
        data = text.encode("utf-8")
        handle = BlobHandle(hashlib.sha256(data).hexdigest(), len(data), SAVED_TEXT)
        self.named.setdefault(handle.sha256, NamedText(handle, text))
        return self.named[handle.sha256]

    def _close_user_side(self) -> None:
        if self.results or self.texts:
            self.messages.append(Message("user", (*self.results, *self.texts)))
            self.results.clear()
            self.texts.clear()


def _with_your_changes(text: str, event: Event) -> str:
    # Said for as long as the call is shown, a stub's too, since the call is
    # shown as the model wrote it.
    note = changed_note(event.payload)
    return text if note is None else f"{text}\n\n{note}"


def unwrapped(text: str) -> tuple[str, dict[str, object] | None, str]:
    """Give the text inside a result from outside, what wraps it, and what follows."""
    # A tainted result is one JSON object, perhaps with a warning
    # after it. The text inside is cut, so the object stays whole.
    bare = harness_texts.without_warnings(text)
    try:
        loaded: object = json.loads(bare)
    except ValueError:
        return text, None, ""
    if not isinstance(loaded, dict):
        return text, None, ""
    wrapper = dict(cast(dict[str, object], loaded))
    inner = wrapper.get("outside_text")
    if not isinstance(inner, str):
        return text, None, ""
    return inner, wrapper, text[len(bare) :]


def _harness_note(event: Event) -> list[Part]:
    # The events the model is told of in a note, and nothing for any other.
    if event.type == RUN_END:
        return _run_end_note(event)
    if event.type == EFFECTS_UNDONE:
        return [TextPart(undone_note(event.payload))]
    if event.type == REPLY_SENT_BACK:
        return [TextPart(sent_back_note(event))]
    if event.type == SIGNED_IN_AGAIN:
        return [TextPart(signed_in_note(event))]
    return []


def _run_end_note(event: Event) -> list[Part]:
    reason = event.payload.get("reason")
    if not isinstance(reason, str):
        raise ValueError("a run_end names its reason")
    note = harness_texts.run_end_note(reason)
    return [] if note is None else [TextPart(note)]


def _does_not_fit(what: str) -> Failure:
    return Failure(
        kind="fatal",
        effect="none",
        message=f"{what} does not fit.",
        source=_SOURCE,
    )
