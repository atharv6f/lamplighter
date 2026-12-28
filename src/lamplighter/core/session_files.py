"""The files your messages hold, their numbers, and how the model is shown them."""

import json
from collections.abc import Sequence

from lamplighter.core.harness_texts import TABLE_FILE_NOTE, file_note
from lamplighter.core.result_share import share_level
from lamplighter.ports import (
    MOST_MESSAGE_IMAGES,
    USER_MESSAGE,
    AttachedFile,
    Event,
    JsonObject,
    SentFile,
    TextPart,
    from_stored,
    output_id,
    to_plain,
)

# The most characters of text the files and links of one message show together,
# about ten full pages. A model that needs the rest reads on, a part at a time.
MOST_SHOWN_CHARS = 30_000


def files_of(payload: JsonObject) -> tuple[SentFile, ...]:
    """Give the files of a message, in their own order.

    One saved before it could hold files has none. Raises ValueError for
    files that do not fit.
    """
    saved = payload.get("files", [])
    if not isinstance(saved, list):
        raise ValueError("the files of a message are a list")
    return tuple(from_stored(SentFile, file) for file in saved)


def session_files(events: Sequence[Event]) -> tuple[AttachedFile, ...]:
    """Give every file of a session, so the first is the one numbered 1."""
    return tuple(
        sent.file
        for event in events
        if event.type == USER_MESSAGE
        for sent in files_of(event.payload)
    )


def sent_files(
    files: Sequence[tuple[AttachedFile, str]],
    own_images: int,
    beside: Sequence[int] = (),
) -> tuple[SentFile, ...]:
    """Say how much each file of a message shows, given each with its whole text.

    Small files are shown whole, and what they leave is shared evenly by the
    larger ones and by what the message links, whose lengths are `beside`.
    The same goes for the pictures of pages, which have the
    room the message's `own_images` leave.
    """
    level = share_level([*(len(text) for _, text in files), *beside], MOST_SHOWN_CHARS)
    room = max(0, MOST_MESSAGE_IMAGES - own_images)
    most = share_level([len(file.pictures) for file, _ in files], room)
    return tuple(
        SentFile(file, text[:level], min(most, len(file.pictures)))
        for file, text in files
    )


def shown_files(payload: JsonObject, first_number: int) -> tuple[TextPart, ...]:
    """Give a message's files as the model is shown them.

    Each is wrapped as outside text is, with a note that says how to read
    what is not shown. The key order is fixed, so the note comes first.
    """
    parts: list[TextPart] = []
    for number, sent in enumerate(files_of(payload), first_number):
        file = sent.file
        wrapper = {
            "from": f"file {number}",
            "name": file.name,
            "note": _note(file, len(sent.shown)),
        }
        if sent.shown:
            wrapper["outside_text"] = sent.shown
        parts.append(TextPart(json.dumps(wrapper, ensure_ascii=False)))
    return tuple(parts)


def with_files_left_out(payload: JsonObject) -> JsonObject:
    """Give a message's payload with none of its files' text, only where it is."""
    files = files_of(payload)
    if not files:
        return payload
    bare = [to_plain(SentFile(sent.file, "", sent.pictured)) for sent in files]
    return {**payload, "files": bare}


def _note(file: AttachedFile, shown: int) -> str:
    starts = [(start.page, start.offset) for start in file.starts]
    saved_as = output_id(file.text)
    note = file_note(_what(file), file.characters, shown, saved_as, starts)
    return note + TABLE_FILE_NOTE if _is_table(file) else note


def _is_table(file: AttachedFile) -> bool:
    """Say whether a sheet can be made from the file."""
    is_csv = file.kind == "text" and file.name.lower().endswith((".csv", ".tsv"))
    return file.kind == "workbook" or is_csv


def _what(file: AttachedFile) -> str:
    if file.kind == "workbook":
        return "Excel file"
    if file.kind == "word":
        return "Word file"
    if file.pages is None:
        return "text file"
    return "PDF of 1 page" if file.pages == 1 else f"PDF of {file.pages} pages"
