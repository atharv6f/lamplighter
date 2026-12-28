"""The pinned part: what a summary never stands in for, rebuilt from the log. Pure.

It is built from the events below the cut in force at every build, and
never from a summary, so your words, the changes whose outcome is not
known and the files that were changed reach the model word for word.
"""

from collections.abc import Sequence

from lamplighter.core import harness_texts
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.session_files import shown_files, with_files_left_out
from lamplighter.core.session_images import (
    FirstNumbers,
    first_numbers,
    image_labels,
    shown_images,
)
from lamplighter.core.session_links import shown_links, with_links_left_out
from lamplighter.core.token_estimate import Rate, part_bytes, tokens_at
from lamplighter.core.user_message import shown_before, shown_text
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Event,
    JsonObject,
    Part,
)

# The newest notes of unknown outcomes that are kept, and the newest files.
MOST_NOTES = 20
MOST_FILES = 50
# The target of a change that names the whole work folder and no one file.
_WHOLE_FOLDER = "."


def pinned_text(
    events: Sequence[Event], cut: int, most_user_tokens: int, fixed: Rate
) -> str:
    """Give the pinned part of the events below `cut`, or "" when it is empty.

    `events` are the session's up to the compaction. Every message of yours
    in the run open then is in it. Older ones follow, newest first, while
    they fit in what `most_user_tokens` leaves once that run's are counted.
    A line counts the older ones left out, so the model knows its view of
    them is the summary's.
    Then the newest notes of changes whose outcome is not known,
    then the files changed and the count of shell commands.

    Raises ValueError for an event whose payload does not fit its type.
    """
    below = [event for event in events if event.seq < cut]
    parts = [
        _messages(below, _open_run_start(events), most_user_tokens, fixed),
        _notes(below),
        _files(below),
    ]
    return "\n".join(part for part in parts if part)


def _messages(
    below: Sequence[Event], run_start: int | None, most_tokens: int, fixed: Rate
) -> str:
    messages = [event for event in below if event.type == USER_MESSAGE]
    if not messages:
        return ""
    chosen = _chosen(messages, run_start, most_tokens, fixed)
    lines = [harness_texts.PINNED_MESSAGES_LINE]
    if len(chosen) < len(messages):
        lines.append(harness_texts.messages_left_out(len(messages) - len(chosen)))
    numbers = first_numbers(below)
    for event in chosen:
        # The labels stay with the words, so the model knows an image was
        # there even when the image itself is no longer shown. The note of a
        # file or a linked chat stays too, which says how to read it again.
        first = numbers[event.seq]
        labels = image_labels(event.payload, first)
        notes, before = _added_notes(event, first), shown_before(event.payload)
        past = [part.text for part in before]
        said = [*labels, *notes, shown_text(event.payload), *past]
        lines.append(f"<user_message>{'\n'.join(said)}</user_message>")
    return "\n".join(lines)


def pinned_images(
    events: Sequence[Event], cut: int, most_user_tokens: int, fixed: Rate
) -> tuple[Part, ...]:
    """Give the images shown again beside the pinned part, each after its label.

    They are those of the messages `pinned_text` holds, given the same
    arguments: the newest messages' first, while all of a message's images
    fit in what the words leave of `most_user_tokens`. So a run that is
    still at work on a screenshot can go on looking at it. Raises
    ValueError for an event whose payload does not fit its type.
    """
    messages = [e for e in events if e.seq < cut and e.type == USER_MESSAGE]
    chosen = _chosen(messages, _open_run_start(events), most_user_tokens, fixed)
    left = most_user_tokens - sum(_tokens(event, fixed) for event in chosen)
    numbers = first_numbers(events)
    parts: tuple[Part, ...] = ()
    for event in reversed(chosen):
        shown = shown_images(event.payload, numbers[event.seq])
        left -= tokens_at(fixed, sum(part_bytes(part) for part in shown))
        if left < 0:
            break
        parts = (*shown, *parts)
    return parts


def _added_notes(event: Event, first: FirstNumbers) -> list[str]:
    files = shown_files(with_files_left_out(event.payload), first.file)
    links = shown_links(with_links_left_out(event.payload))
    return [part.text for part in (*files, *links)]


def _chosen(
    messages: Sequence[Event], run_start: int | None, most_tokens: int, fixed: Rate
) -> list[Event]:
    must = [e for e in messages if run_start is not None and e.seq > run_start]
    left = most_tokens - sum(_tokens(event, fixed) for event in must)
    chosen = list(must)
    for event in reversed(messages[: len(messages) - len(must)]):
        cost = _tokens(event, fixed)
        if cost > left:
            break
        left -= cost
        chosen.append(event)
    return sorted(chosen, key=lambda event: event.seq)


def _notes(below: Sequence[Event]) -> str:
    notes: list[str] = []
    for intent, result in _changes_answered(below):
        if result.get("harness") in harness_texts.UNSETTLED_REASONS:
            target = _text(intent, "target")
            notes.append(f'<note target="{target}">{_text(result, "text")}</note>')
    if not notes:
        return ""
    lines = [harness_texts.PINNED_NOTES_LINE]
    if len(notes) > MOST_NOTES:
        lines.append(harness_texts.notes_left_out(len(notes) - MOST_NOTES))
    return "\n".join([*lines, *notes[-MOST_NOTES:]])


def _files(below: Sequence[Event]) -> str:
    files: list[str] = []
    shell = 0
    for event in below:
        if event.type != TOOL_INTENT or not _is_change(event.payload):
            continue
        target = _text(event.payload, "target")
        if target == _WHOLE_FOLDER:
            shell += 1
        elif target not in files:
            files.append(target)
    lines: list[str] = []
    if files:
        more = max(0, len(files) - MOST_FILES)
        lines.append(harness_texts.files_changed_line(files[-MOST_FILES:], more))
    if shell:
        lines.append(harness_texts.shell_commands_line(shell))
    return "\n".join(lines)


def _changes_answered(below: Sequence[Event]) -> list[tuple[JsonObject, JsonObject]]:
    # Paired as the run view pairs them. Calls run one at a time, and each
    # has its result before the next starts, so an intent with the id of a
    # call still open is that call started again after a kill, not a new
    # call. Two calls may share an id, in one reply or in two, since a
    # local server may give each reply's calls the same ids.
    intents: list[JsonObject] = []
    found: list[tuple[JsonObject, JsonObject]] = []
    for event in below:
        if event.type == TOOL_INTENT:
            call_id = event.payload.get("call_id")
            if all(intent.get("call_id") != call_id for intent in intents):
                intents.append(event.payload)
        elif event.type == TOOL_RESULT:
            call_id = _text(event.payload, "call_id")
            place = next(
                (at for at, i in enumerate(intents) if i.get("call_id") == call_id),
                None,
            )
            if place is not None:
                intent = intents.pop(place)
                if _is_change(intent):
                    found.append((intent, event.payload))
    return found


def _is_change(payload: JsonObject) -> bool:
    # An intent saved before calls had a class names no change.
    action_class = payload.get("action_class")
    return isinstance(action_class, str) and action_class != "read"


def _open_run_start(events: Sequence[Event]) -> int | None:
    for event in reversed(events):
        if event.type == RUN_END:
            return None
        if event.type == RUN_STARTED:
            return event.seq
    return None


def _tokens(event: Event, fixed: Rate) -> int:
    # A file's note is as long whatever the file's number is.
    past = [part.text for part in shown_before(event.payload)]
    notes = _added_notes(event, FirstNumbers(1, 1))
    said = [*notes, shown_text(event.payload), *past]
    return tokens_at(fixed, sum(len(text.encode("utf-8")) for text in said))


def _text(payload: JsonObject, name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"a payload has no text field {name}")
    return value
