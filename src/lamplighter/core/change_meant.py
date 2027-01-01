"""Reads a change that a model wrote loosely as the one thing it can mean. Pure.

Each case here was seen with a model on this Mac, which wrote the same change
again in another form after each refusal. Only a change with one possible meaning
is read. One with two is refused, in words that say what to send.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.artifact_edits import object_in
from lamplighter.core.artifact_tabs import tab_holding, tab_view, tabs_of
from lamplighter.core.row_as_list import cells_changed
from lamplighter.ports import (
    FIRST,
    LAST,
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    JsonObject,
    JsonValue,
    is_part_id,
)

# How a text with parts under it opens: a heading's marks, a tag, or JSON.
_OPENING = re.compile(r"\s*(?:```json\s*)?(#+(?= )|<\w+|\{)")
_SHOWN_ID = re.compile(r', "(?:part": "p-[a-z0-9]{12}|near": "[^"]*)"')
_ONLY_SHOWN = (',\n"drawings": [', ',\n"groups": [')
# What a table's text may say without a word of its columns or its rows.
_ABOUT_THE_TABLE = frozenset({"name", "note", "filter", "sort"})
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
_SAID_AGAIN = (
    "These words are there already. To have them there twice, say where with after or"
    " before."
)
_IN_A_TAB = " Give the tab's id as part with it."


@dataclass(frozen=True, slots=True)
class _Within:
    """What a change is made in: the artifact, or the tab that it names a part of.

    `type` is None when there are tabs and the change names none of them. `whole` is
    how a change names all of it: a tab by its id, and an artifact without tabs by
    its type, such as `whiteboard`.
    """

    type: ArtifactType | None
    whole: str | None
    at: ArtifactAt


def meant(form: ArtifactForm, at: ArtifactAt, change: JsonObject) -> JsonObject | str:
    """Give the change in the form it was asked for, or say why it isn't clear."""
    do = change.get("do")
    if do not in ("replace", "write", "add"):
        return change
    within = _within(form, at, change)
    if do == "add" and _leaves_the_table_open(within, change):
        return _WHICH_TABLE + (_IN_A_TAB if tabs_of(at) else "")
    if do == "add" and _says_it_again(form, at, change):
        return _SAID_AGAIN
    plain = _with_place(within, {**change, **_as_written(within, change)})
    if do == "replace":
        return _with_cells(within, plain)
    return _with_text(form, at, within, plain)


def says_only_of_the_table(text: str) -> bool:
    """Say whether a text says how a table is looked at or called, and no more.

    What it leaves out of the table then stays.
    """
    said = object_in(text).keys()
    return len(said) > 0 and said <= _ABOUT_THE_TABLE


def _within(form: ArtifactForm, at: ArtifactAt, change: JsonObject) -> _Within:
    if not tabs_of(at):
        return _Within(form.type, form.type, at)
    for name in ("part", "after", "before"):
        said = change.get(name)
        tab = tab_holding(at, said) if isinstance(said, str) else None
        if tab is not None:
            return _Within(tab.type, tab.part_id, tab_view(at, tab))
    return _Within(None, None, at)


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
    if is_part_id(said) or said in (FIRST, LAST):
        return said
    for at in known:
        if said == form.type and not tabs_of(at):
            # It stands for all of it, whatever a part is called.
            return said
        if any(part.part_id == f"p-{said}" for part in at.parts):
            return f"p-{said}"
        if called := form.called(at, said):
            # Two when it was read are not one now because the other has gone.
            return called[0] if len(called) == 1 else said
    return said


def _as_written(within: _Within, change: JsonObject) -> JsonObject:
    """Take out the ids that read_artifact shows in a whiteboard's text.

    A model copies them with the words it was shown, and the board's own text has
    none, so the words would not be found.
    """
    if within.type != "whiteboard":
        return {}
    return {
        name: _without_ids(said)
        for name in ("old", "new")
        if isinstance(said := change.get(name), str)
    }


def _without_ids(text: str) -> str:
    """Give a board's text without its ids, its groups and what was drawn by hand."""
    plain = _SHOWN_ID.sub("", text)
    for opening in _ONLY_SHOWN:
        before, _, listed = plain.rpartition(opening)
        rest = _REST_OF_LIST.match(listed) if before else None
        plain = plain if rest is None else before + listed[rest.end() :]
    return plain


def _with_cells(within: _Within, change: JsonObject) -> JsonObject:
    """Read a row replaced as the list it was shown as a write of its new cells."""
    part, old, new = (change.get(name) for name in ("part", "old", "new"))
    if within.type != "sheet":
        return change
    if (
        not isinstance(part, str)
        or not isinstance(old, str)
        or not isinstance(new, str)
    ):
        return change
    cells = cells_changed(within.at.parts, part, old, new)
    if cells is None:
        return change
    text = json.dumps(cells, ensure_ascii=False)
    return {"do": "write", "part": part, "text": text}


def _with_text(
    form: ArtifactForm, at: ArtifactAt, within: _Within, change: dict[str, JsonValue]
) -> JsonObject | str:
    """Take the words of a write or an add from `new`, where only that has them."""
    if change["do"] == "write" and "old" in change:
        return _OLD_IN_WRITE
    new = change.pop("new", None)
    # An empty one is a field filled in for nothing.
    if not isinstance(new, str) or not new or new == change.get("text"):
        return change
    text = change.get("text")
    if isinstance(text, str) and text.strip().casefold() == within.type:
        # It only says what the text is for. The words themselves are in `new`.
        del change["text"]
    if "text" in change:
        return _TWO_TEXTS.format(do=change["do"])
    if change["do"] == "write":
        part = change.get("part")
        scope = form.scope(at, part if isinstance(part, str) else None)
        about_one_table = part not in (None, within.whole) and says_only_of_the_table(
            new
        )
        keeps_the_rest = within.type == "sheet" and (len(scope) == 1 or about_one_table)
        now = form.written(at, scope)
        if not keeps_the_rest and not _says_it_all(within.type, scope, now, new):
            return _ONLY_SOME
    return {**change, "text": new}


def _says_it_all(
    kind: ArtifactType | None, scope: Sequence[str], now: str, new: str
) -> bool:
    """Say whether `new` is a whole text for what a write puts it in place of.

    A model that left out `old` means a few words by it, or only what is new. Read
    as the whole, they would take all the rest out.
    """
    if 2 * len("".join(new.split())) < len("".join(now.split())):
        return False
    if kind == "whiteboard":
        return set(_BOX.findall(now)) <= set(_BOX.findall(new))
    if len(scope) == 1 and kind != "page":
        return True
    there, given = _OPENING.match(now), _OPENING.match(new)
    if there is None or given is None or there[1] != given[1]:
        return False
    # A heading alone is most likely only the new heading.
    return not given[1].startswith("#") or "\n" in new.strip()


def _leaves_the_table_open(within: _Within, change: JsonObject) -> bool:
    """Say whether what is added to a sheet could go into more than one table."""
    if within.type != "sheet" or change.get("after") in (FIRST, LAST):
        return False
    names_all = within.whole in (change.get("part"), change.get("after"))
    tables = sum(part.parent is None for part in within.at.parts)
    return tables > 1 and (names_all or not _names_a_place(change))


def _says_it_again(form: ArtifactForm, at: ArtifactAt, change: JsonObject) -> bool:
    """Say whether an add with no place only holds words that are there already.

    A model that has just added something sends it once more now and then.
    """
    said = change.get("text") or change.get("new")
    if _names_a_place(change) or not isinstance(said, str) or not said.strip():
        return False
    return said.strip() in form.written(at, form.scope(at, None))


def _names_a_place(change: JsonObject) -> bool:
    return any(name in change for name in ("part", "after", "before"))


def _with_place(within: _Within, change: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """Read the type, such as `whiteboard`, in place of an id as all of it.

    What is added with no place goes last, as the tool says.
    A page's words are in its one part, whatever a model calls the place they stand in,
    such as `script`.
    """
    part = change.get("part")
    if change["do"] == "add" and change.get("after") == "true" and part is not None:
        # The part is named, and this only says that it goes after it.
        del change["after"]
    if within.whole is None or within.whole != within.type:
        # A tab is named by its id, which the tab's form takes as all of it.
        return change
    whole = part == within.type or (
        within.type == "page"
        and change["do"] == "replace"
        and isinstance(part, str)
        and not is_part_id(part)
    )
    if whole:
        del change["part"]
    if change["do"] != "add":
        return change
    if change.get("after") == within.type:
        change["after"] = LAST
    if not _names_a_place(change):
        change["after"] = LAST
    return change
