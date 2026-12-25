"""Builds again what a model was sent at one step, from the log as saved. Pure.

A request is built from the session's events before it and the text its
history was shown under, which the context step saves as a blob before
each request it sends. The builder is pure, so the same events and the
same text give the same request. The code that built it may have
changed since, so the size the request was saved with is checked: a
request whose size differs is not given as what was sent.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.context_build import (
    SUMMARIZER_FRONT,
    History,
    HistoryRules,
    history_of,
    rules_in_force,
    summary_history,
)
from lamplighter.core.context_plan import summary_forms
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.event_types import COMPACTION_REQUEST, MODEL_REQUEST
from lamplighter.core.live_path import live_path
from lamplighter.core.prompt_front import Front
from lamplighter.core.repair_context import repair_shown, shown_events
from lamplighter.core.token_estimate import front_bytes, messages_bytes
from lamplighter.ports import Event, Failure, Message, from_stored

_SOURCE = "sent_request"


@dataclass(frozen=True, slots=True)
class ShownUnder:
    """What a request's history was shown under: the front, settings and limit."""

    front: Front
    context: ContextSettings
    limit: int


@dataclass(frozen=True, slots=True)
class SentRequest:
    """What one request sent: its front, its messages, and the rules that cut them.

    `front` is what it was sent under, which for a summary request is the
    summarizer's. `history` holds the texts its stubs and cuts saved aside.
    """

    front: Front
    messages: tuple[Message, ...]
    rules: HistoryRules
    history: History


def read_shown_under(data: bytes) -> ShownUnder | None:
    """Give what the saved text holds, or None when it is not that text."""
    try:
        plain = json.loads(data.decode("utf-8"))
        front = from_stored(Front, plain["front"])
        context = from_stored(ContextSettings, plain["context"])
        limit = plain["limit"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(limit, int):
        return None
    return ShownUnder(front, context, limit)


def sent_request(
    before: Sequence[Event], asked: Event, shown: ShownUnder
) -> SentRequest | Failure | None:
    """Give what the request `asked` sent, built from the session's events `before` it.

    `before` are the session's own events with a lower seq, as the run
    read them when it built the request. Gives None when no way the
    request could have been built has the size it was saved with, and the
    builder's `needs_user` or `fatal` for a log it cannot read.
    """
    if asked.type not in (MODEL_REQUEST, COMPACTION_REQUEST):
        raise ValueError("only a model_request or a compaction_request was sent")
    try:
        live = live_path(before)
        repair = repair_shown(live)
        events = shown_events(live, repair)
        rules = replace(rules_in_force(events), repair=repair)
    except ValueError:
        return _unreadable()
    step = history_of(events, shown.front, shown.context, shown.limit, rules)
    if isinstance(step, Failure):
        return step
    if asked.type == MODEL_REQUEST:
        found = SentRequest(shown.front, step.messages, rules, step)
        return found if _has_saved_size(found, asked) else None
    return _summary_sent(events, asked, shown, rules, step)


def _summary_sent(
    events: Sequence[Event],
    asked: Event,
    shown: ShownUnder,
    rules: HistoryRules,
    step: History,
) -> SentRequest | Failure | None:
    # The plan sends the first form that fits the model's window. The fit
    # is worked from the size alone, so the first form with the saved size
    # is the one sent: an earlier form of that size would have fitted too.
    cut = asked.payload.get("cut")
    if not isinstance(cut, int):
        return _unreadable()
    found = rules.reductions
    places = [place for place in step.places if found.cut < place <= cut]
    for form in summary_forms(found, cut, places, rules.repair):
        history = summary_history(
            events, shown.front, shown.context, shown.limit, form, cut
        )
        if isinstance(history, Failure):
            return history
        sent = SentRequest(SUMMARIZER_FRONT, history.messages, form, history)
        if _has_saved_size(sent, asked):
            return sent
    return None


def _has_saved_size(sent: SentRequest, asked: Event) -> bool:
    size = front_bytes(sent.front.tools, sent.front.system)
    return size + messages_bytes(sent.messages) == asked.payload.get("size_bytes")


def _unreadable() -> Failure:
    return Failure(
        kind="fatal",
        effect="none",
        message="A reduction or a repair in the log does not fit its type.",
        source=_SOURCE,
    )
