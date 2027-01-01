"""The tabs of an artifact: each is an artifact of its own type inside it. Pure.

A tab is a part at the top, of the kind `tab`. Its name is what stands on it, its
`type` is in its settings, and all it holds is under it. An artifact without tabs
holds its parts at the top itself, as every one did when it was made.

A tab is worked on as an artifact without tabs: `tab_view` gives it as one, and
`into_tab` takes the edits made of that back into the whole.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast, get_args

from lamplighter.ports import (
    FIRST,
    LAST,
    TAB,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    ArtifactType,
    JsonObject,
    JsonValue,
    MovePart,
    NewPartId,
)

_PART_ID = re.compile(r"\bp-[0-9a-f]{12}\b")
MOST_TABS = 20
LONGEST_NAME = 60
NEEDS_A_NAME = f"A tab needs a name of at most {LONGEST_NAME} characters."
_TYPES = get_args(ArtifactType.__value__)
# What the first tab is called when an artifact gets its second.
_FIRST_NAMES: dict[ArtifactType, str] = {
    "document": "Document",
    "sheet": "Sheet",
    "slides": "Slides",
    "page": "Page",
    "whiteboard": "Whiteboard",
}


@dataclass(frozen=True, slots=True)
class Tab:
    """A tab: its part, what stands on it, and the type of what it holds."""

    part_id: str
    name: str
    type: ArtifactType


def tabs_of(at: ArtifactAt) -> tuple[Tab, ...]:
    """Give the tabs in their order, or none for an artifact without any."""
    return tuple(
        Tab(part.part_id, part.name, cast(ArtifactType, part.settings["type"]))
        for part in at.parts
        if part.parent is None
        and part.kind == TAB
        and part.settings.get("type") in _TYPES
    )


def tab_holding(at: ArtifactAt, part_id: str | None) -> Tab | None:
    """Give the tab that is this part or holds it. None when no tab does."""
    above = {part.part_id: part.parent for part in at.parts}
    # A cell is named by its row and its column.
    part_id = None if part_id is None else part_id.partition(".")[0]
    while part_id is not None and above.get(part_id) is not None:
        part_id = above[part_id]
    return next((tab for tab in tabs_of(at) if tab.part_id == part_id), None)


def tab_view(at: ArtifactAt, tab: Tab) -> ArtifactAt:
    """Give a tab as an artifact without tabs, of the tab's own type."""
    held = {tab.part_id}
    parts: list[ArtifactPart] = []
    others: list[ArtifactPart] = []
    # Each part comes before those under it.
    for part in at.parts:
        if part.parent in held:
            held.add(part.part_id)
            is_top = part.parent == tab.part_id
            parts.append(replace(part, parent=None) if is_top else part)
        elif part.part_id != tab.part_id:
            others.append(part)
    return replace(
        at,
        head=replace(at.head, type=tab.type),
        parts=tuple(parts),
        tab=tab.part_id,
        others=tuple(others),
    )


def into_tab(
    edits: Sequence[ArtifactEdit], tab_id: str | None
) -> tuple[ArtifactEdit, ...]:
    """Give the edits made of a tab's view as edits of the whole artifact."""
    if tab_id is None:
        return tuple(edits)
    return tuple(
        replace(edit, parent=tab_id)
        if isinstance(edit, AddPart | MovePart) and edit.parent is None
        else edit
        for edit in edits
    )


def view_on(at: ArtifactAt, part_id: str | None) -> tuple[ArtifactAt, Tab | None]:
    """Give what a part is in as an artifact without tabs, and its tab if it has one."""
    tab = tab_holding(at, part_id)
    return (at, None) if tab is None else (tab_view(at, tab), tab)


def types_in(at: ArtifactAt, part_id: str | None) -> tuple[ArtifactType, ...]:
    """Give the type of what a part is in, or every type there is with no part."""
    if part_id is None:
        return tuple(tab.type for tab in tabs_of(at)) or (at.head.type,)
    return (view_on(at, part_id)[0].head.type,)


def held_as(at: ArtifactAt, kind: ArtifactType) -> tuple[tuple[str, ArtifactAt], ...]:
    """Give what is of one type, by the names of the tabs it is in.

    An artifact without tabs is given whole, under no name.
    """
    if not tabs_of(at):
        return (("", at),) if at.head.type == kind else ()
    return tuple(
        (tab.name, tab_view(at, tab)) for tab in tabs_of(at) if tab.type == kind
    )


def with_first_tab(at: ArtifactAt, new_id: NewPartId) -> tuple[ArtifactEdit, ...]:
    """Give the edits that put all of an artifact without tabs into its first tab."""
    if tabs_of(at):
        return ()
    tab = Tab(new_id(), _FIRST_NAMES[at.head.type], at.head.type)
    top = [part.part_id for part in at.parts if part.parent is None]
    return (
        tab_part(tab, FIRST),
        *(MovePart(each, at.version, tab.part_id, LAST) for each in top),
    )


def tab_part(tab: Tab, after: str) -> AddPart:
    """Give the edit that adds a tab with nothing in it yet."""
    return AddPart(
        tab.part_id, TAB, None, after, name=tab.name, settings={"type": tab.type}
    )


def in_tabs(
    parts: Sequence[AddPart],
    tabs: Sequence[tuple[str, int]],
    kind: ArtifactType,
    new_id: NewPartId,
) -> tuple[AddPart, ...]:
    """Put the first parts of an artifact into tabs of its type.

    `tabs` has each tab's name, and how many of the parts at the top are in it.
    """
    made = [(Tab(new_id(), name, kind), count) for name, count in tabs]
    holding = iter([tab.part_id for tab, count in made for _ in range(count)])
    return (
        *(tab_part(tab, LAST) for tab, _ in made),
        *(
            # What it stood after may be in another tab, and they come in order.
            replace(part, parent=next(holding), after=LAST)
            if part.parent is None
            else part
            for part in parts
        ),
    )


def is_tab_name(name: str) -> bool:
    """Say whether a tab can be called this."""
    return 0 < len(name) <= LONGEST_NAME


def copied(
    at: ArtifactAt, words: Callable[[ArtifactPart], str], new_id: NewPartId
) -> tuple[AddPart, ...]:
    """Give the edits that add everything in an artifact once more.

    Parts name each other: a formula its columns, a row its cells, an arrow its
    boxes. In the copy they name the copies.
    """
    ids = {part.part_id: new_id() for part in at.parts}
    return tuple(
        AddPart(
            ids[part.part_id],
            part.kind,
            None if part.parent is None else ids[part.parent],
            LAST,
            cast(JsonObject, _with_ids(part.body, ids)),
            words(part),
            part.name,
            cast(JsonObject, _with_ids(part.settings, ids)),
        )
        for part in at.parts
    )


def _with_ids(value: JsonValue, ids: Mapping[str, str]) -> JsonValue:
    match value:
        case str():
            return _PART_ID.sub(lambda found: ids.get(found[0], found[0]), value)
        case Mapping():
            return {str(_with_ids(k, ids)): _with_ids(v, ids) for k, v in value.items()}
        case list() | tuple():
            return [_with_ids(each, ids) for each in value]
        case _:
            return value
