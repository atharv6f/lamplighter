"""Reads a change that a model wrote loosely as the one thing it can mean. Pure.

Each case here was seen with a model on this Mac, which wrote the same change
again in another form after each refusal. Only a change with one possible meaning
is read. One with two is refused, in words that say what to send.
"""

import re
from collections.abc import Sequence

from lamplighter.ports import (
    FIRST,
    LAST,
    ArtifactAt,
    ArtifactForm,
    JsonObject,
    JsonValue,
    is_part_id,
)

# How a text with parts under it opens: a heading's marks, a tag, or JSON.
_OPENING = re.compile(r"\s*(?:```json\s*)?(#+(?= )|<\w+|\{)")
_SHOWN_ID = re.compile(r', "part": "p-[a-z0-9]{12}"')
# A name in the list can hold a bracket of its own.
_REST_OF_LIST = re.compile(r'(?:"(?:[^"\\]|\\.)*"|[^"\]])*+\]')
_BOX = re.compile(r'"id"\s*:\s*"([^"]+)"')
_TWO_TEXTS = (
    "{do} takes its words in text alone, and here new says something else. Give all"
    " of them in text, and leave new out."
)
_OLD_IN_WRITE = (
    "write puts a whole new text in place of all that is there, and old is only for"
    " replace. To put words in place of others, use replace with old and new. To"
    " write it all anew, use write with text and without old."
)
_ONLY_SOME = (
    "write puts a whole new text in place of all that is there, and new alone does"
    " not say that all of it goes. To write it all anew, give all of it in text. To"
    " put words in place of others, use replace with old and new. To put more beside"
    " what is there, use add."
)
# It names no table: a name can be a stranger's words, and a refusal is read as the
# harness's own.
_WHICH_TABLE = (
    "The sheet has several tables. To put something in one, give that table's id as"
    " part. To add a table, use after last."
)


def meant(form: ArtifactForm, at: ArtifactAt, change: JsonObject) -> JsonObject | str:
    """Give the change in the form it was asked for, or say why it isn't clear."""
    do = change.get("do")
    if do not in ("replace", "write", "add"):
        return change
    if _is_a_row_anew(form, at, change):
        return {"do": "write", "part": change["part"], "text": change["new"]}
    to_all = form.type in (change.get("part"), change.get("after"))
    if (
        do == "add"
        and (to_all or not _names_a_place(change))
        and _has_tables_to_choose(form, at)
    ):
        return _WHICH_TABLE
    plain = _with_place(form, {**change, **_as_written(form, change)})
    return plain if do == "replace" else _with_text(form, at, plain)


def with_ids(
    form: ArtifactForm, known: Sequence[ArtifactAt], change: JsonObject
) -> JsonObject:
    """Put a part's id where a model gave the part's own name, such as `b5`.

    `known` is the artifact as the model read it, then as it is now. What it read
    comes first, since the name may be another part's by now.
    """
    ids = {
        name: _id_of(form, known, said)
        for name in ("part", "after", "before")
        if isinstance(said := change.get(name), str)
    }
    return {**change, **ids}


def _id_of(form: ArtifactForm, known: Sequence[ArtifactAt], said: str) -> str:
    if is_part_id(said) or said in (FIRST, LAST, form.type):
        return said
    for at in known:
        if any(part.part_id == f"p-{said}" for part in at.parts):
            return f"p-{said}"
        if called := form.called(at, said):
            # Two when it was read are not one now because the other has gone.
            return called[0] if len(called) == 1 else said
    return said


def _as_written(form: ArtifactForm, change: JsonObject) -> JsonObject:
    """Take out the ids that read_artifact shows in a whiteboard's text.

    A model copies them with the words it was shown, and the board's own text has
    none, so the words would not be found.
    """
    if form.type != "whiteboard":
        return {}
    return {
        name: _without_ids(said)
        for name in ("old", "new")
        if isinstance(said := change.get(name), str)
    }


def _without_ids(text: str) -> str:
    """Give a board's text without its parts' ids and the list of its groups."""
    plain = _SHOWN_ID.sub("", text)
    before, _, groups = plain.rpartition(',\n"groups": [')
    rest = _REST_OF_LIST.match(groups) if before else None
    return plain if rest is None else before + groups[rest.end() :]


def _with_text(
    form: ArtifactForm, at: ArtifactAt, change: dict[str, JsonValue]
) -> JsonObject | str:
    """Take the words of a write or an add from `new`, where only that has them."""
    if change["do"] == "write" and "old" in change:
        return _OLD_IN_WRITE
    new = change.pop("new", None)
    # An empty one is a field filled in for nothing.
    if not isinstance(new, str) or not new or new == change.get("text"):
        return change
    if "text" in change:
        return _TWO_TEXTS.format(do=change["do"])
    if change["do"] == "write" and not _says_it_all(form, at, change.get("part"), new):
        return _ONLY_SOME
    return {**change, "text": new}


def _says_it_all(form: ArtifactForm, at: ArtifactAt, part: JsonValue, new: str) -> bool:
    """Say whether `new` is a whole text for what a write puts it in place of.

    A model that left out `old` means a few words by it, or only what is new. Read
    as the whole, they would take all the rest out.
    """
    scope = form.scope(at, part if isinstance(part, str) else None)
    if form.type == "sheet" and len(scope) == 1:
        # A row or a column keeps what its text leaves out.
        return True
    now = form.written(at, scope)
    if 2 * len("".join(new.split())) < len("".join(now.split())):
        return False
    if form.type == "whiteboard":
        return set(_BOX.findall(now)) <= set(_BOX.findall(new))
    if len(scope) == 1 and form.type != "page":
        return True
    there, given = _OPENING.match(now), _OPENING.match(new)
    if there is None or given is None or there[1] != given[1]:
        return False
    # A heading alone is most likely only the new heading.
    return not given[1].startswith("#") or "\n" in new.strip()


def _has_tables_to_choose(form: ArtifactForm, at: ArtifactAt) -> bool:
    return form.type == "sheet" and sum(part.parent is None for part in at.parts) > 1


def _names_a_place(change: JsonObject) -> bool:
    return any(name in change for name in ("part", "after", "before"))


def _is_a_row_anew(form: ArtifactForm, at: ArtifactAt, change: JsonObject) -> bool:
    """Say whether a replace in a sheet gives cells of one row, and no old words.

    A row, a column or a number keeps what its text leaves out, so to write it
    takes nothing else out.
    """
    part, new = change.get("part"), change.get("new")
    return (
        change.get("do") == "replace"
        and form.type == "sheet"
        and isinstance(part, str)
        and isinstance(new, str)
        and new.lstrip().startswith("{")
        and not change.keys() & {"old", "text"}
        and len(form.scope(at, part)) == 1
    )


def _with_place(
    form: ArtifactForm, change: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    """Read the type, such as `whiteboard`, in place of an id as all of it.

    A whiteboard has no order, a page is one part, and a sheet's new rows go under
    the others, so what is added to one needs no place. A page's words are in its one
    part, whatever a model calls the place they stand in, such as `script`.
    """
    part = change.get("part")
    whole = part == form.type or (
        form.type == "page"
        and change["do"] == "replace"
        and isinstance(part, str)
        and not is_part_id(part)
    )
    if whole:
        del change["part"]
    if change["do"] != "add":
        return change
    if change.get("after") == "true" and "part" in change:
        # The part is named, and this only says that it goes after it.
        del change["after"]
    if change.get("after") == form.type:
        change["after"] = LAST
    if not _names_a_place(change) and (
        whole or form.type in ("whiteboard", "page", "sheet")
    ):
        change["after"] = LAST
    return change
