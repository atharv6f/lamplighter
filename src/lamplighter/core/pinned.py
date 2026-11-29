"""The pinned part: what a summary never stands in for, rebuilt from the log. Pure.

It is built from the events below the cut in force at every build, and
never from a summary, so your words, the changes whose outcome is not
known and the files that were changed reach the model word for word.
"""

from collections.abc import Sequence

from lamplighter.core import harness_texts
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.token_estimate import Rate, tokens_at
from lamplighter.core.user_message import shown_text
from lamplighter.ports import RUN_END, RUN_STARTED, USER_MESSAGE, Event, JsonObject

# The newest notes of unknown outcomes that are kept, and the newest files.
MOST_NOTES = 20
MOST_FILES = 50
# The target of a change that names the whole work folder and no one file.
_WHOLE_FOLDER = "."


def pinned_text(
    events: Sequence[Event], cut: int, most_user_tokens: int, fixed: Rate
) -> str:
    """Give the pinned part of the events below `cut`, or "" when it is empty.

    Every message of yours in the open run is in it. Older ones follow,
    newest first, while they fit in what `most_user_tokens` leaves once the
    open run's are counted, so the same ones are chosen again when that
    run ends, as long as its own fit the share. A line counts the older
    ones left out, so the model knows its view of them is the summary's.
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
    must = [e for e in messages if run_start is not None and e.seq > run_start]
    left = most_tokens - sum(_tokens(event, fixed) for event in must)
    chosen = list(must)
    for event in reversed(messages[: len(messages) - len(must)]):
        cost = _tokens(event, fixed)
        if cost > left:
            break
        left -= cost
        chosen.append(event)
    if not messages:
        return ""
    lines = [harness_texts.PINNED_MESSAGES_LINE]
    if len(chosen) < len(messages):
        lines.append(harness_texts.messages_left_out(len(messages) - len(chosen)))
    for event in sorted(chosen, key=lambda event: event.seq):
        lines.append(f"<user_message>{shown_text(event.payload)}</user_message>")
    return "\n".join(lines)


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
    return tokens_at(fixed, len(shown_text(event.payload).encode("utf-8")))


def _text(payload: JsonObject, name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"a payload has no text field {name}")
    return value
