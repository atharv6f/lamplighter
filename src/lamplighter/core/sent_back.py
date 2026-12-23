"""Why a run's whole reply is given back to the model instead of to you. Pure.

A model can stop before the work is done and write as if it were: it opens
your calendar, looks at nothing in it, and says you have no concert, or it
says an event was added and never adds it. The log and the effect ledger
show both, whatever the reply says, so it is they that decide, and the
model is told what they hold.
"""

from collections.abc import Sequence

from lamplighter.core import harness_texts
from lamplighter.core.claimed_change import reply_differs
from lamplighter.core.connector_grant import (
    is_connector_name,
    server_of,
    server_opened_by,
)
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.ports import Effect, Event


def why_sent_back(
    text: str, view: RunView, spec: RunSpec, effects: Sequence[Effect]
) -> str | None:
    """Give the note a whole reply goes back to the model with, or None.

    `text` is what the run would tell you, and `effects` are the session's
    rows. A reply goes back when the run opened an account and called none
    of its tools, or when the reply says something was changed and nothing
    was. A rehearsal's changes are never made, and its model is told to go
    on as far as it can without them, so what it says of them is left alone.
    """
    reasons: list[str] = []
    unread = opened_and_not_used(view, spec)
    if unread:
        reasons.append(harness_texts.opened_and_not_used(unread))
    if spec.kind != "shadow" and reply_differs(text, view, effects):
        reasons.append(harness_texts.CLAIMED_AND_NOT_DONE)
    return harness_texts.sent_back(reasons) if reasons else None


def opened_and_not_used(view: RunView, spec: RunSpec) -> tuple[str, ...]:
    """Give the tools the run opened an account with and then left it at that.

    A call of the account's own tool counts whatever came of it: the model
    looked, and was told what went wrong.
    """
    names = [call.key[0] for call in view.calls]
    used = {server_of(name) for name in names if is_connector_name(name)}
    opened = {
        call.key[0]: server_opened_by(call.key[0], spec.connector_sets)
        for call in view.calls
        if call.result is not None and not call.is_error
    }
    return tuple(
        name
        for name, server in opened.items()
        if server is not None and server not in used
    )


def sent_back_note(event: Event) -> str:
    """Give the note a saved `reply_sent_back` holds, as the model reads it.

    It is saved with the event, so a later change of its words never
    changes a request the session already made.
    """
    note = event.payload.get("note")
    if not isinstance(note, str):
        raise ValueError("a reply_sent_back holds its note")
    return note
