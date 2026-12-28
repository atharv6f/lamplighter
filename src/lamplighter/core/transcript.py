"""Rebuilds the conversation the model sees from the saved events of a session."""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from lamplighter.core.answer_style import StyleNotes, style_notes, with_style
from lamplighter.core.changed_call import changed_note
from lamplighter.core.event_types import (
    EFFECTS_UNDONE,
    MODEL_RESPONSE,
    READ_VERSION,
    REPLY_SENT_BACK,
    SIGNED_IN_AGAIN,
    TOOL_RESULT,
)
from lamplighter.core.harness_texts import (
    CUT_REPLY_NOTE,
    EMPTY_REPLY_NOTE,
    run_end_note,
)
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import (
    as_sent_back,
    is_cut,
    is_empty,
    is_stopped,
    is_whole,
    text_sent_back,
)
from lamplighter.core.sent_back import sent_back_note
from lamplighter.core.session_images import (
    FirstNumbers,
    first_numbers,
    shown_result_images,
)
from lamplighter.core.sign_in_wait import signed_in_note
from lamplighter.core.undo_note import undone_note
from lamplighter.core.user_message import shown_message, shown_text
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    Event,
    Failure,
    ImagePart,
    Message,
    Part,
    TextPart,
    ToolResultPart,
    from_stored,
)

_SOURCE = "transcript"


def rebuild_messages(events: Sequence[Event]) -> tuple[Message, ...] | Failure:
    """Give the transcript of one session's events, oldest first.

    A user message, a tool result, the note after an empty reply or a reply
    cut at the output limit, the note after a run that did not end `done`
    and the note after an undo each add a part on the user side, a message
    with images or files one for each of them too. The user
    side parts between two replies become one message, tool results first
    and texts after, each in event order.
    A whole reply is added as one assistant message, without its blank
    text parts. A reply that failed or was refused is left out, and no
    missing tool result is ever made up. Every other event adds nothing.

    Gives `needs_user` for a type or version this code cannot read, and
    `fatal` for a payload that does not fit its type.
    """
    messages: list[Message] = []
    results: list[Part] = []
    texts: list[Part] = []
    try:
        numbers = first_numbers(events)
        styles = style_notes(events, 0)
    except ValueError:
        return _does_not_fit("What is saved with a message")
    for event in events:
        if READ_VERSION.get(event.type) != event.v:
            return Failure(
                kind="needs_user",
                effect="none",
                message=f"This code cannot read a {event.type} event at version"
                f" {event.v}, at seq {event.seq}.",
                source=_SOURCE,
            )
        try:
            read = _read(event, numbers, styles)
        except ValueError:
            return _does_not_fit(f"The {event.type} event at seq {event.seq}")
        for added in read:
            if isinstance(added, ToolResultPart):
                results.append(added)
            elif isinstance(added, TextPart | ImagePart):
                texts.append(added)
            else:
                _close_user_side(messages, results, texts)
                messages.append(added)
    _close_user_side(messages, results, texts)
    return tuple(messages)


type _Added = TextPart | ImagePart | ToolResultPart | Message


def _read(
    event: Event, numbers: Mapping[int, FirstNumbers], styles: StyleNotes
) -> tuple[_Added, ...]:
    if event.type == USER_MESSAGE:
        text = with_style(styles.by_seq.get(event.seq), shown_text(event.payload))
        return shown_message(event.payload, text, numbers[event.seq])
    if event.type == TOOL_RESULT:
        part = from_stored(ToolResultPart, event.payload)
        images = shown_result_images(event.payload, numbers[event.seq])
        note = changed_note(event.payload)
        text = part.text if note is None else f"{part.text}\n\n{note}"
        return (replace(part, text=text, images=images),)
    if event.type == MODEL_RESPONSE:
        return _from_reply(from_stored(Reply, event.payload))
    if event.type == REPLY_SENT_BACK:
        return (TextPart(text=sent_back_note(event)),)
    if event.type == SIGNED_IN_AGAIN:
        return (TextPart(text=signed_in_note(event)),)
    if event.type == RUN_END:
        reason = event.payload.get("reason")
        if not isinstance(reason, str):
            raise ValueError("a run_end names its reason")
        note = run_end_note(reason)
        return () if note is None else (TextPart(text=note),)
    if event.type == EFFECTS_UNDONE:
        return (TextPart(text=undone_note(event.payload)),)
    return ()


def _from_reply(reply: Reply) -> tuple[_Added, ...]:
    # A cut reply is followed by its note, since the model is asked again.
    cut = (TextPart(text=CUT_REPLY_NOTE),) if is_cut(reply) else ()
    if is_stopped(reply):
        # So the model can go on from the words you read, if you ask it to.
        return (text_sent_back(reply.message),)
    if is_whole(reply):
        return (as_sent_back(reply.message), *cut)
    if is_empty(reply):
        # The empty reply is never sent back, so its note joins the user
        # message that the empty reply answered.
        return cut or (TextPart(text=EMPTY_REPLY_NOTE),)
    return ()


def _does_not_fit(what: str) -> Failure:
    return Failure(
        kind="fatal", effect="none", message=f"{what} does not fit.", source=_SOURCE
    )


def _close_user_side(
    messages: list[Message], results: list[Part], texts: list[Part]
) -> None:
    if results or texts:
        messages.append(Message(role="user", parts=(*results, *texts)))
        results.clear()
        texts.clear()
