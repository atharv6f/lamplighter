"""Carries out one model call: save the request, ask the model, save the reply.

A step's call and a summary call are made the same way, and differ only
in the event types they save, the output they ask for and whether the
model may reason first.
"""

from collections.abc import Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from typing import Any, Literal, cast

from lamplighter.core.account_step import PlacedReply, in_their_accounts
from lamplighter.core.context_build import Built
from lamplighter.core.context_plan import Compact
from lamplighter.core.cost import (
    NO_COUNTS,
    Prices,
    cost_micro_dollars,
    cost_with_no_cache,
)
from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_GAVE_WAY,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.harness_texts import MODEL_OUT_OF_TIME, MODEL_STOPPED
from lamplighter.core.interruptible import CutShort, Finished, NotStarted, interruptible
from lamplighter.core.limits import time_left_ms
from lamplighter.core.observers import (
    ModelCallEnded,
    ModelCallStarted,
    ModelWriting,
    notify,
    tell_writing,
)
from lamplighter.core.prompt_limit import own_output
from lamplighter.core.reply import Reply, fold_reply
from lamplighter.core.reply_shape import final_text, is_stopped
from lamplighter.core.right_of_way import call_signal
from lamplighter.core.route_table import NamedModel
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import elapsed_ms, in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.thinking import effort_for, least_effort, thinking_used
from lamplighter.ports import (
    BlobHandle,
    Clock,
    Effort,
    ErrorEvent,
    Event,
    Failure,
    JsonObject,
    ModelClient,
    ModelEvent,
    ModelRequest,
    TextEvent,
    event_id_for,
    to_plain,
    utc_text,
)

_SOURCE = "run_turn"

_OUT_OF_TIME = ErrorEvent(
    failure=Failure(
        kind="timeout", effect="none", message=MODEL_OUT_OF_TIME, source=_SOURCE
    ),
    model_reported=None,
    skipped=0,
)


# How a reply that your stop cut short ends. It is saved only when some of
# its text had arrived.
_STOPPED = ErrorEvent(
    failure=Failure(
        kind="cancelled", effect="none", message=MODEL_STOPPED, source=_SOURCE
    ),
    model_reported=None,
    skipped=0,
)


@dataclass(frozen=True, slots=True)
class _Kinds:
    # The event types a call saves before it and after it, and whether its
    # text is told to the writing observers as it comes. A summary's is not,
    # since it is no reply to the owner. A stop keeps only a text that was told.
    asked: str
    answered: str
    told_as_written: bool


_STEP = _Kinds(MODEL_REQUEST, MODEL_RESPONSE, True)
_SUMMARY = _Kinds(COMPACTION_REQUEST, COMPACTION, False)


async def call_model(
    session_id: str,
    view: RunView,
    events: Sequence[Event],
    built: Built,
    blobs: tuple[BlobHandle, ...],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Save `model_request`, call the run's model with `built`, and save its reply.

    `events` are the session's on its live path, which say what account each
    call of the reply goes to.

    The call asks for the run's output cap, or the model's own most when
    that is less.

    The request is saved with the hash of what its history is shown under,
    its size, its estimate, the output it asks for, how hard the model is
    told to think, its cache hints and
    `blobs`, the handles of the blobs it brings into a prompt, which are
    saved already. The first request of a
    session under a hash lists that text's blob there too; later ones name
    it by the hash alone.
    It is saved first, so a call lost to a kill still counts as a step. Its
    deadline is the smaller of the setting and the time the run has left,
    which is at least 1 ms because the time limit is checked before this
    move is picked. A stop cuts the call short: the text that had arrived is
    saved as a `cancelled` reply, and nothing is saved when there was none. A
    call still running one cancel bound after its deadline is cut, and
    saved as a `timeout` failure with what had arrived. A call dropped so a
    chat can go first, or because you paused all work, saves `model_gave_way`
    and nothing of the reply.
    """
    if view.route is None:
        raise ValueError("a model is called only after the run chose one")
    profile = spec.model(view.route.model).profile
    output = own_output(profile, spec.model_max_output)
    return await _exchange(
        session_id, view, events, _STEP, built, output, blobs, {}, spec, deps
    )


async def call_for_summary(
    session_id: str,
    view: RunView,
    compact: Compact,
    blobs: tuple[BlobHandle, ...],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Save `compaction_request`, call the run's model for a summary, save `compaction`.

    The call is made as a step's is, with its own output limit, and counts
    as a step. It asks the model for no tool call and as little thinking as it
    can do. Both
    events carry the cut. Tool calls in the reply, if a model makes one
    anyway, are saved as they came and never run.
    """
    cut: JsonObject = {"cut": compact.cut}
    return await _exchange(
        session_id,
        view,
        (),
        _SUMMARY,
        compact.request,
        compact.max_output,
        blobs,
        cut,
        spec,
        deps,
    )


async def ask_named(
    session_id: str,
    named: NamedModel,
    request: ModelRequest,
    spec: RunSpec,
    deps: Deps,
) -> Reply | None:
    """Ask a model something beside the run's own steps, and save nothing.

    It thinks as little as it can. None says that it made way for a chat, or that
    you stopped it.
    """
    request = replace(request, effort=least_effort(named.profile))
    reply = await _ask(session_id, named, request, [], _untold, spec, deps)
    return None if reply == "gave_way" or reply is None or is_stopped(reply) else reply


def _untold(text: str) -> None:
    del text


async def _exchange(
    session_id: str,
    view: RunView,
    events: Sequence[Event],
    kinds: _Kinds,
    built: Built,
    max_output: int,
    blobs: tuple[BlobHandle, ...],
    extra: JsonObject,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    if view.route is None:
        raise ValueError("a model is called only after the run chose one")
    named = spec.model(view.route.model)
    effort = _effort(kinds, named, spec)
    deadline_ms = min(spec.model_deadline_ms, time_left_ms(view, spec))
    # The request and its reply carry the step the request begins.
    asked = replace(view, step=view.step + 1)
    asking: JsonObject = {
        **extra,
        "deadline_ms": deadline_ms,
        "model_name": named.name,
        "model": named.profile.model,
        "provider": named.profile.adapter,
        **({} if named.label is None else {"model_label": named.label}),
        "built_under": built.built_under,
        "size_bytes": built.size_bytes,
        # With the front and the history, these make the request whole, so
        # a developer can send it again exactly as it was.
        "max_output": max_output,
        "cache_hints": [to_plain(hint) for hint in built.cache_hints],
        "estimate": built.estimate,
        "blobs": [to_plain(handle) for handle in blobs],
        **_told_to_think(named, spec, effort),
    }
    request_event = in_run(asked, utc_text(deps.clock.now()), kinds.asked, asking)
    request_seq = await deps.log.append(session_id, (request_event,), view.last_seq)
    if isinstance(request_seq, Failure):
        return request_seq
    request = replace(
        built.request(max_output, deadline_ms, spec.model_retries),
        effort=effort,
    )
    run_id, step = open_run_id(view), view.step + 1
    started = ModelCallStarted(session_id, run_id, step, request)
    await notify(deps.observers.before_model, started, deps.clock)

    def written(text: str) -> None:
        if kinds.told_as_written:
            record = ModelWriting(session_id, run_id, step, text)
            tell_writing(deps.observers.writing, record)

    written("")
    start = deps.clock.monotonic()
    first_text: list[float] = []
    reply = await _ask(session_id, named, request, first_text, written, spec, deps)
    if reply == "gave_way":
        gave = in_run(
            asked,
            utc_text(deps.clock.now()),
            MODEL_GAVE_WAY,
            {},
            cause=event_id_for(session_id, request_seq),
        )
        noted = await deps.log.append(session_id, (gave,), request_seq)
        return noted if isinstance(noted, Failure) else None
    duration_ms = elapsed_ms(start, deps.clock.monotonic())
    if reply is None or (is_stopped(reply) and not kinds.told_as_written):
        # Nothing more is saved. The request stays, and counts as a step.
        return None
    # A summary's calls are never run, so none of them goes to an account.
    placed = (
        await in_their_accounts(reply, events, spec, deps)
        if kinds.told_as_written
        else PlacedReply(reply, ())
    )
    if isinstance(placed, Failure):
        return placed
    reply = placed.reply
    # A reply with no text, such as one of only tool calls, has no time.
    first: JsonObject = (
        {"first_text_ms": elapsed_ms(start, first_text[0])} if first_text else {}
    )
    response = in_run(
        asked,
        utc_text(deps.clock.now()),
        kinds.answered,
        {**reply_payload(reply, named.prices), **first, **extra},
        cause=event_id_for(session_id, request_seq),
        duration_ms=duration_ms,
    )
    picks = [
        in_run(asked, response.at, ACCOUNT_PICKED, pick, cause=response.cause)
        for pick in placed.picks
    ]
    saved = await deps.log.append(session_id, (response, *picks), request_seq)
    if isinstance(saved, Failure):
        return saved
    ended = ModelCallEnded(session_id, run_id, step, reply, duration_ms)
    await notify(deps.observers.after_model, ended, deps.clock)
    return None


def _effort(kinds: _Kinds, named: NamedModel, spec: RunSpec) -> Effort | None:
    if kinds is _SUMMARY:
        # A model that thinks before a summary tends to carry on the task in
        # its head instead of writing the summary.
        return least_effort(named.profile)
    return effort_for(named.profile, spec.thinking)


def _told_to_think(
    named: NamedModel, spec: RunSpec, effort: Effort | None
) -> JsonObject:
    # The word is for you to read: which of yours the effort stands for. A model
    # with no such choice has none, and one told nothing has no effort.
    word = thinking_used(named.profile, spec.thinking)
    told: JsonObject = {} if effort is None else {"effort": effort}
    return told if word is None else {**told, "thinking": word}


async def ask_aside(
    session_id: str,
    named: NamedModel,
    request: ModelRequest,
    spec: RunSpec,
    deps: Deps,
) -> Reply | Literal["gave_way"] | None:
    """Ask a model one thing beside the run's own steps, and save nothing.

    It is cut by a stop, by its deadline and by a chat that needs the model, as a
    step's call is. None is for one that a stop cut before any text had come.
    """
    return await _ask(session_id, named, request, [], _told_to_nobody, spec, deps)


def _told_to_nobody(text: str) -> None:
    """Take the text of a call that is no reply to you."""


async def _ask(
    session_id: str,
    named: NamedModel,
    request: ModelRequest,
    first_text: list[float],
    written: Callable[[str], None],
    spec: RunSpec,
    deps: Deps,
) -> Reply | Literal["gave_way"] | None:
    # None when a stop kept the call from starting, or cut it short before
    # any text you could read had arrived.
    stop = deps.running.signal_for(session_id)
    got: list[ModelEvent] = []
    raced = await interruptible(
        _read_stream(
            deps.models[named.name], request, got, first_text, written, deps.clock
        ),
        call_signal(stop, deps.way, named.profile.stays_on_mac),
        deps.clock,
        # The adapter keeps the deadline itself. This is the backstop behind
        # it, so no rule of the loop rests on an adapter behaving well.
        allowance_s=(request.deadline_ms + spec.cancel_bound_ms) / 1000,
        bound_s=spec.cancel_bound_ms / 1000,
    )
    match raced:
        case NotStarted() | CutShort(reason="stop") if not stop.known():
            # No stop of yours: a chat needs the model, or you paused.
            return "gave_way"
        case NotStarted():
            return None
        case CutShort(reason="stop"):
            so_far = fold_reply([*got, _STOPPED])
            return so_far if final_text(so_far) else None
        case CutShort():
            return fold_reply([*got, _OUT_OF_TIME])
        case Finished():
            return fold_reply(got)


async def _read_stream(
    model: ModelClient,
    request: ModelRequest,
    got: list[ModelEvent],
    first_text: list[float],
    written: Callable[[str], None],
    clock: Clock,
) -> None:
    # The events are kept outside the task, so the part of a reply that
    # arrived before a cut is not lost. Closing the stream, which a cancel
    # does here, ends the call. The time of the first piece of text is kept
    # the same way, so the time to a first reply can be read from the log.
    text = _TextSoFar()
    async with aclosing(model.stream(request)) as stream:
        async for event in stream:
            if isinstance(event, TextEvent):
                if not first_text:
                    first_text.append(clock.monotonic())
                written(text.add(event))
            got.append(event)


class _TextSoFar:
    # The text of a reply as it streams in, with its text parts joined by a
    # blank line, as the reply's final text joins them. A piece of a new
    # part starts that part. Pieces arrive in order, so a part never
    # resumes after the next one starts.

    def __init__(self) -> None:
        self._text = ""
        self._part: int | None = None

    def add(self, piece: TextEvent) -> str:
        if self._part is not None and piece.index != self._part and self._text:
            self._text += "\n\n"
        self._part = piece.index
        self._text += piece.text
        return self._text


def reply_payload(reply: Reply, prices: Prices | None) -> JsonObject:
    """Give the saved form of a reply, with its cost when the cost is known.

    A model with no prices gives a reply with no cost, never a cost of 0. A
    reply with no token counts, such as one the server refused, is priced as
    one with every count missing: on a model whose prices are all 0 it costs
    0, and on any other its cost is not known.
    """
    payload = cast(dict[str, Any], to_plain(reply))
    if prices is not None:
        cost = cost_micro_dollars(reply.usage or NO_COUNTS, prices)
        if cost is not None:
            payload["cost_micro_dollars"] = cost
        # Saved with the reply, since the prices may be others by the time
        # someone asks what the cache saved.
        with_no_cache = cost_with_no_cache(reply.usage or NO_COUNTS, prices)
        if with_no_cache is not None:
            payload["cost_with_no_cache"] = with_no_cache
    return payload
