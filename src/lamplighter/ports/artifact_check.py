"""Checks what is asked of the artifact stores, so every one refuses the same things."""

import re
from collections.abc import Mapping, Sequence
from typing import cast, get_args

from lamplighter.ports.artifact_comments import (
    CommentState,
    NewComment,
    NewCommentLine,
)
from lamplighter.ports.artifact_store import (
    FIRST,
    LAST,
    AddPart,
    ArtifactChange,
    ArtifactEdit,
    ArtifactType,
    GoBack,
    GoBackLayout,
    Look,
    MovePart,
    NewArtifact,
    SetLook,
    SetTitle,
    ShapePart,
    TakeBack,
    TakeOutPart,
    WriteCells,
    WritePart,
)
from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_text import saved_size
from lamplighter.ports.thing_change import ChangedBy, by_problem
from lamplighter.ports.value_rules import (
    is_artifact_id,
    is_comment_id,
    is_id,
    is_native_text,
    is_one_line,
    is_part_id,
)

_KIND = re.compile(r"[a-z][a-z_]{0,31}")
_COLOR = re.compile(r"#[0-9a-f]{6}")
_FONT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ]{0,63}")
_LONGEST_NAME = 256
_LARGEST_SIZE = 400
LONGEST_SEARCH = 256
_MOST_FOUND = 1_000
# How deep a part's JSON may go. Reading and writing JSON goes one call
# deeper for each level, so a text of brackets alone could end the service.
_DEEPEST = 32
# Each is one call at a press of "Update now", made one after another.
_MOST_LOOK_UPS = 20
_TYPES = get_args(ArtifactType.__value__)
_STATES = get_args(CommentState.__value__)
_NO_TITLE = "A title must be 1 to 256 long, on one line."


def look_problem(look: Look) -> str | None:
    """Name what is wrong with a look, or None.

    All of a look but its name is written into the style of a page, so
    nothing but a color, a plain font name or a number may be in it.
    """
    if not _is_name(look.name):
        return "A look's name must be 1 to 256 long, on one line."
    colors = (look.page, look.text, look.quiet, look.accent)
    if any(_COLOR.fullmatch(color) is None for color in colors):
        return "A look's color must be # and six small hex digits."
    if any(
        _FONT.fullmatch(font) is None for font in (look.heading_font, look.text_font)
    ):
        return "A look's font must be 1 to 64 letters, digits and spaces."
    if not (_is_size(look.heading_size, 1) and _is_size(look.text_size, 1)):
        return f"A look's sizes must be 1 to {_LARGEST_SIZE}."
    if look.spacing not in ("tight", "normal", "airy"):
        return "A look's spacing must be tight, normal or airy."
    if not _is_size(look.corners, 0):
        return f"A look's corners must be 0 to {_LARGEST_SIZE}."
    return None


def _is_size(size: object, least: int) -> bool:
    # A half or a tick would be saved, and could not be read back.
    return type(size) is int and least <= size <= _LARGEST_SIZE


def _is_name(text: str) -> bool:
    return is_native_text(text) and is_one_line(text)


def check_new_artifact(
    new: NewArtifact, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for an artifact no store may make, or None."""
    if not is_artifact_id(new.artifact_id):
        return invalid("An artifact's id must be a- and 12 hex digits.", source)
    if new.type not in _TYPES:
        return invalid(f"An artifact is one of {', '.join(_TYPES)}.", source)
    if not _is_name(new.title):
        return invalid(_NO_TITLE, source)
    wrong = check_nesting(new.parts, source)
    if wrong is not None:
        return wrong
    problem = (
        look_problem(new.look)
        or _line_problem(new.line)
        or by_problem(new.by)
        or _parts(new.parts)
    )
    if problem is not None:
        return invalid(problem, source)
    return _check_sizes((new.title, new.line, *new.parts), max_record_bytes, source)


def check_artifact_change(
    change: ArtifactChange, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for a change no store may save, or None."""
    if not is_artifact_id(change.artifact_id):
        return invalid("An artifact's id must be a- and 12 hex digits.", source)
    if not _is_name(change.change_id):
        return invalid("A change's id must be 1 to 256 long, on one line.", source)
    wrong = check_nesting(change.edits, source)
    if wrong is not None:
        return wrong
    if any(_is_too_deep(each.arguments) for each in change.look_ups):
        return invalid(f"A look-up goes over {_DEEPEST} levels deep.", source)
    if len(change.look_ups) > _MOST_LOOK_UPS:
        return invalid(f"A change keeps at most {_MOST_LOOK_UPS} look-ups.", source)
    problem = (
        _line_problem(change.line) or by_problem(change.by) or _parts(change.edits)
    )
    if problem is None and change.comment_line is not None:
        problem = _comment_line_problem(change.comment_line)
    if problem is not None:
        return invalid(problem, source)
    values = (change.line, change.comment_line, *change.look_ups, *change.edits)
    return _check_sizes(values, max_record_bytes, source)


def check_nesting(edits: Sequence[ArtifactEdit], source: str) -> Failure | None:
    """Give the Failure for an edit whose JSON goes too deep, or None.

    This comes before anything else that goes through the JSON.
    """
    for edit in edits:
        match edit:
            case AddPart():
                values = (edit.body, edit.settings)
            case WritePart():
                values = (edit.body,)
            case WriteCells():
                values = (edit.cells,)
            case ShapePart():
                values = (edit.settings,)
            case _:
                continue
        if any(map(_is_too_deep, values)):
            return invalid(f"A part's JSON goes over {_DEEPEST} levels deep.", source)
    return None


def _is_too_deep(value: object) -> bool:
    level = [value]
    for _ in range(_DEEPEST + 1):
        below: list[object] = []
        for each in level:
            if isinstance(each, Mapping):
                below += cast(Mapping[str, object], each).values()
            elif isinstance(each, list | tuple):
                below += cast(Sequence[object], each)
        if not below:
            return False
        level = below
    return True


def check_comment(
    comment: NewComment, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for a comment no store may save, or None."""
    problem = None
    if not is_comment_id(comment.comment_id):
        problem = "A comment's id must be c- and 12 hex digits."
    elif not is_artifact_id(comment.artifact_id):
        problem = "An artifact's id must be a- and 12 hex digits."
    elif comment.part_id is not None and not is_part_id(comment.part_id):
        problem = "A part's id must be p- and 12 hex digits."
    elif comment.session_id is not None and not is_id(comment.session_id):
        problem = "The session id breaks the id rule."
    elif not comment.text:
        problem = "A comment must say something."
    else:
        problem = by_problem(comment.by)
    if problem is not None:
        return invalid(problem, source)
    return _check_sizes((comment,), max_record_bytes, source)


def check_comment_line(
    line: NewCommentLine, by: ChangedBy, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for a comment's line no store may save, or None."""
    problem = _comment_line_problem(line) or by_problem(by)
    if problem is not None:
        return invalid(problem, source)
    return _check_sizes((line,), max_record_bytes, source)


def check_search(typed: str, limit: int, source: str) -> Failure | None:
    """Give the Failure for a search no library may make, or None.

    A search takes longer the more words it has, so a whole page pasted
    into it would stop everything else.
    """
    if len(typed) > LONGEST_SEARCH:
        return invalid(f"A search is at most {LONGEST_SEARCH} long.", source)
    if limit > _MOST_FOUND:
        return invalid(f"A search gives at most {_MOST_FOUND} artifacts.", source)
    return None


def _comment_line_problem(line: NewCommentLine) -> str | None:
    if not is_comment_id(line.comment_id):
        return "A comment's id must be c- and 12 hex digits."
    if line.after < 1:
        return "A comment's line comes after line 1 or a later one."
    if line.state not in _STATES:
        return f"A comment's line is one of {', '.join(_STATES)}."
    return None


def _line_problem(line: str) -> str | None:
    if len(line) <= _LONGEST_NAME and is_one_line(line):
        return None
    return "A version's line is at most 256 long, on one line."


def _parts(edits: Sequence[ArtifactEdit]) -> str | None:
    return next(filter(None, map(_edit_problem, edits)), None)


def _edit_problem(edit: ArtifactEdit) -> str | None:
    match edit:
        case SetLook():
            return look_problem(edit.look)
        case SetTitle():
            return None if _is_name(edit.title) else _NO_TITLE
        case GoBack() | GoBackLayout():
            return None if edit.to >= 1 else "The first version is 1."
        case TakeBack():
            if edit.version < 2:
                return "Only version 2 or a later one can be taken back."
            if edit.read_at < edit.version:
                return "read_at of a version taken back is that version or later."
            return None
        case _:
            return _part_problem(edit)


def _part_problem(
    edit: AddPart | WritePart | WriteCells | MovePart | ShapePart | TakeOutPart,
) -> str | None:
    if not is_part_id(edit.part_id):
        return "A part's id must be p- and 12 hex digits."
    if isinstance(edit, AddPart) and _KIND.fullmatch(edit.kind) is None:
        return "A part's kind must be 1 to 32 small letters and _."
    if isinstance(edit, (AddPart, MovePart)):
        if edit.parent is not None and not is_part_id(edit.parent):
            return "A part's parent must be a part's id."
        if edit.after not in (FIRST, LAST) and not is_part_id(edit.after):
            return "A part goes first, last or after a part's id."
    if isinstance(edit, (AddPart, ShapePart)) and not (
        len(edit.name) <= _LONGEST_NAME and is_one_line(edit.name)
    ):
        return "A part's name is at most 256 long, on one line."
    return None


def _check_sizes(
    values: Sequence[object], max_record_bytes: int, source: str
) -> Failure | None:
    # Each value is measured by itself. Cells land in a row that holds others
    # too, so the store measures that row again once they are in it. Text
    # that cannot be written as UTF-8 is refused here too.
    for value in values:
        try:
            size = saved_size(value)
        except ValueError:
            return invalid("A value of the change cannot be saved as JSON.", source)
        if size > max_record_bytes:
            return Failure(
                kind="too_large",
                effect="none",
                message=f"A part of the change is over {max_record_bytes} bytes.",
                source=source,
            )
    return None
