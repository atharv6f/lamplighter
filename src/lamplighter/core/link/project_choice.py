"""The fold's cases for what a run asked you, or handed you, and the apps it needs.

Each is made by the result of the call that asked or handed over, beside the
call's step. The question of a job's run is made by its reply instead. The run
of a question ends with it, so what closes the question is your next message,
a newer question, or a change to an earlier message. An app a chat needs is
asked for the same way, and closed by the message the service sends once you
connect it. A job's run goes on without the app, so its session keeps what it
asked for and has no open choice for it.
"""

from dataclasses import dataclass, replace
from urllib.parse import quote_plus

from lamplighter.core.asking import (
    ASK_YOU,
    HAND_OVER,
    SKIPPED,
    Asked,
    asked_of,
    handed_of,
)
from lamplighter.core.connect_app import CONNECT_APP, app_ask_of
from lamplighter.core.job_ending import JobQuestion
from lamplighter.core.job_question import as_asked
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import AppWanted, Folded, SessionFold
from lamplighter.core.questions_in_a_row import asks_back
from lamplighter.ports import Event, ToolCallPart
from lamplighter.ports import owner_records as records

# Where a search of what you have to finish opens.
_SEARCH = "https://duckduckgo.com/?q="
_TOOLS = (ASK_YOU, HAND_OVER, CONNECT_APP)


@dataclass(frozen=True, slots=True)
class _Card:
    # The question, or why an app is needed, with what the card needs beside it.
    # `several` and `of` are as the model gave them, and never set for an app.
    question: str
    answers: tuple[records.MarkedText, ...] = ()
    app: records.AppNeeded | None = None
    several: bool = False
    of: int | None = None


def asked_or_handed(folded: Folded, event: Event) -> Folded:
    """Add what the call asked you or handed you, once its result says it did."""
    fold = folded.fold
    found = _call_done(fold, event)
    if found is None or fold.session is None or event.run_id is None:
        return folded
    place, call = found
    base = f"{fold.session_id}/{fold.reply.seq if fold.reply else 0}/{place}"
    if call.name == ASK_YOU:
        asked = asked_of(call.arguments or {})
        return _asked(folded, f"{base}/asked", event, _told(asked))
    if call.name == CONNECT_APP:
        return _needs_an_app(folded, call, f"{base}/asked", event)
    handed = handed_of(call.arguments or {})
    words = handed.search
    item = records.HandedItem(
        id=f"{base}/handed",
        run=event.run_id,
        at=event.at,
        what=marked(handed.what, "model"),
        opens=handed.address or f"{_SEARCH}{quote_plus(words or '')}",
        search=None if words is None else marked(words, "model"),
    )
    change = records.ItemChange(session=fold.session_id, item=item)
    return replace(folded, changes=(*folded.changes, change))


def job_asked(folded: Folded, question: JobQuestion, event: Event) -> Folded:
    """Add what a job's run asks you, once its reply is saved."""
    item_id = f"{folded.fold.session_id}/{event.seq}/asked"
    asked = _asked(folded, item_id, event, _told(as_asked(question)))
    return replace(asked, fold=replace(asked.fold, job_asked_at=event.at))


def after_message(folded: Folded, event: Event) -> Folded:
    """Close the open choice if the message answers it, or takes it away."""
    fold = folded.fold
    choice, payload = fold.choice, event.payload
    if choice is None:
        return folded
    replaced = payload.get("replaces")
    if replaced is not None and replaced not in fold.after_choice:
        # The message it changes came before the question, which was asked in
        # what is now an earlier version.
        return _ended(folded, "replaced", event.at)
    text = str(payload.get("text")).strip()
    if payload.get("answers") == choice.id:
        if text == SKIPPED:
            return _ended(folded, "skipped", event.at)
        ending = "answered" if choice.app is None else "connected"
        return _ended(folded, ending, event.at)
    if payload.get("outside") is True or payload.get("job_id") is not None:
        return folded
    if asks_back(payload):
        # You asked something back, so the question still waits for you.
        after = (*fold.after_choice, event.event_id)
        return replace(folded, fold=replace(fold, after_choice=after))
    return _ended(folded, "typed", event.at)


def _call_done(fold: SessionFold, event: Event) -> tuple[int, ToolCallPart] | None:
    if fold.reply is None or event.payload.get("is_error") is not False:
        return None
    for place, call in enumerate(fold.reply.calls):
        if call.id == event.payload.get("call_id"):
            return (place, call) if call.name in _TOOLS else None
    return None


def _needs_an_app(
    folded: Folded, call: ToolCallPart, item_id: str, event: Event
) -> Folded:
    fold, ask = folded.fold, app_ask_of(call.arguments or {})
    run = fold.run
    if run is None or run.trigger == "message":
        app = records.AppNeeded(service=ask.app, title=ask.title)
        return _asked(folded, item_id, event, _Card(ask.why, app=app))
    wanted = AppWanted(ask.app, marked(ask.why, "model"), run.id, event.at)
    return replace(folded, fold=replace(fold, wanted=(*fold.wanted, wanted)))


def _told(asked: Asked) -> _Card:
    answers = tuple(marked(answer, "model") for answer in asked.answers)
    return _Card(asked.question, answers, None, asked.several, asked.of)


def _asked(folded: Folded, item_id: str, event: Event, card: _Card) -> Folded:
    if folded.fold.choice is not None:
        folded = _ended(folded, "newer", event.at)
    fold = folded.fold
    session = fold.session
    if session is None or event.run_id is None:
        raise ValueError("a run asks inside a session")
    number, planned = _place_in_a_row(fold, card)
    choice = records.ChoiceItem(
        id=item_id,
        session=session.id,
        run=event.run_id,
        at=event.at,
        question=marked(card.question, "model"),
        answers=card.answers,
        app=card.app,
        several=card.several or None,
        number=number,
        of=planned,
    )
    session = replace(session, choice=choice)
    fold = replace(fold, session=session, choice=choice, after_choice=())
    changes = (
        *folded.changes,
        records.ItemChange(session=session.id, item=choice),
        records.SessionChange(session=session),
    )
    return Folded(fold, changes, True)


def _place_in_a_row(
    fold: SessionFold, card: _Card
) -> tuple[int, int] | tuple[None, None]:
    # Said only when there is more than one. The model may plan fewer than it asks.
    if card.app is not None:
        return None, None
    number = fold.in_a_row.next_number
    planned = max(card.of or 1, number)
    return (None, None) if planned == 1 else (number, planned)


def _ended(folded: Folded, ending: records.ChoiceEnding, at: str) -> Folded:
    fold = folded.fold
    if fold.choice is None or fold.session is None:
        raise ValueError("only an open choice of a session can end")
    choice = replace(fold.choice, ending=ending, ended_at=at)
    session = replace(fold.session, choice=None)
    changes = (
        *folded.changes,
        records.ItemChange(session=session.id, item=choice),
        records.SessionChange(session=session),
    )
    fold = replace(fold, session=session, choice=None, after_choice=())
    return Folded(fold, changes, folded.placed)
