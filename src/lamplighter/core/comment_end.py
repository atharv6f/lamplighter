"""Reads what a comment's helper came to, from its log. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.comment_texts import CHANGE
from lamplighter.core.reply_footer import above_footer
from lamplighter.core.run_view import CallRecord, view_of
from lamplighter.ports import (
    COMMENT_CHANNEL,
    RUN_END,
    USER_MESSAGE,
    Event,
    Failure,
    inbound_event_id,
    read_saved_json,
)

# How a run ends that was open while the settings or the app changed. Nothing
# is wrong with the comment, so it is worked on again.
_START_AGAIN = ("config_changed", "config_reverted")


@dataclass(frozen=True, slots=True)
class CommentEnd:
    """What the run of one message came to.

    `new_text` is the last text it changed the part to, or None. `went_well`
    is False when a limit or a failure ended the run: `words` then say what
    happened, in the harness's own words. `again` says to start over.
    `outside` says it had read text from outside.
    """

    run_id: str
    words: str
    new_text: str | None
    went_well: bool
    again: bool
    outside: bool


def comment_end(
    events: Sequence[Event], message_id: str
) -> CommentEnd | None | Failure:
    """Give what the message's run came to, or None while it has not ended."""
    message = inbound_event_id(COMMENT_CHANNEL, message_id)
    run_id = next(
        (e.run_id for e in events if e.type == USER_MESSAGE and e.event_id == message),
        None,
    )
    if run_id is None:
        return None
    for place, event in enumerate(events):
        if event.type == RUN_END and event.run_id == run_id:
            return _read(run_id, events[:place])
    return None


def _read(run_id: str, events: Sequence[Event]) -> CommentEnd | Failure:
    # Read as it stood just before its end, while the run was still open, so
    # its reply and its calls are read the one way the loop reads them.
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    ending = view.ending
    if ending is None:
        raise ValueError("a comment's run ended without its reply")
    return CommentEnd(
        run_id=run_id,
        words=above_footer(ending.text, ending.footer).strip(),
        new_text=last_kept(view.calls),
        went_well=ending.run_reason == "done",
        again=ending.run_detail in _START_AGAIN,
        outside=view.tainted,
    )


def last_kept(calls: Sequence[CallRecord]) -> str | None:
    """Give the last text a helper called `change` with that could go in, or None."""
    for call in reversed(calls):
        name, form, saved = call.key
        kept = call.result is not None and not call.is_error
        if name != CHANGE or form != "json" or not kept:
            continue
        arguments = read_saved_json(saved)
        text = arguments.get("text") if isinstance(arguments, dict) else None
        if isinstance(text, str):
            return text
    return None
