"""Adds, names and copies the tabs of an artifact. Pure.

A tab is taken out and moved as any other part is.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from itertools import count
from typing import cast

from lamplighter.core.artifact_edits import object_in, with_edits
from lamplighter.core.artifact_tabs import (
    LONGEST_NAME,
    MOST_TABS,
    NEEDS_A_NAME,
    Tab,
    copied,
    into_tab,
    is_tab_name,
    tab_holding,
    tab_part,
    tab_view,
    tabs_of,
    with_first_tab,
)
from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
    ArtifactPart,
    ArtifactType,
    JsonObject,
    NewPartId,
    ShapePart,
    Unreadable,
)

type _Edits = tuple[ArtifactEdit, ...] | Unreadable


def tab_edits(
    forms: Mapping[ArtifactType, ArtifactForm],
    at: ArtifactAt,
    change: JsonObject,
    new_id: NewPartId,
) -> _Edits:
    """Give the edits for an `add_tab`, `name_tab` or `copy_tab`.

    An artifact without tabs first gets one for all that is in it.
    """
    if change.get("do") == "name_tab":
        return _named(at, change)
    first = with_first_tab(at, new_id)
    now = with_edits(at, first)
    if len(tabs_of(now)) >= MOST_TABS:
        return _no(f"It has {MOST_TABS} tabs, which is the most there can be.")
    if change.get("do") == "add_tab":
        done = _added(forms, now, change, new_id)
    else:
        done = _copied(forms, now, change, new_id)
    return done if isinstance(done, Unreadable) else (*first, *done)


def _added(
    forms: Mapping[ArtifactType, ArtifactForm],
    at: ArtifactAt,
    change: JsonObject,
    new_id: NewPartId,
) -> _Edits:
    kind = cast(ArtifactType, change.get("type") or _type_shown(change))
    form = forms.get(kind)
    if form is None:
        return _no(f"add_tab needs type, one of {', '.join(forms)}.")
    name = _free_name(at, change, "Tab")
    parts = _first_parts(form, _said(change, "text"), new_id, at.parts)
    if isinstance(name, Unreadable):
        return name
    if isinstance(parts, Unreadable):
        return parts
    tab = Tab(new_id(), name, kind)
    beside = _said(change, "after") or _said(change, "part")
    after = tab_holding(at, beside)
    place = after.part_id if after else FIRST if beside == FIRST else LAST
    return (tab_part(tab, place), *into_tab(parts, tab.part_id))


# A field that only one type's text has.
_TYPE_OF: Mapping[str, ArtifactType] = {
    "columns": "sheet",
    "tables": "sheet",
    "boxes": "whiteboard",
}


def _type_shown(change: JsonObject) -> ArtifactType | None:
    """Give the type that the text of a new tab shows, when it wasn't said.

    A model whose text was refused sends it right the next time, and often leaves out
    the type that it gave before.
    """
    fields = object_in(_said(change, "text") or "")
    return next((kind for field, kind in _TYPE_OF.items() if field in fields), None)


def _first_parts(
    form: ArtifactForm,
    text: str | None,
    new_id: NewPartId,
    others: Sequence[ArtifactPart],
) -> tuple[AddPart, ...] | Unreadable:
    if text is None:
        return form.blank(new_id)
    parts = form.read(text, new_id, others)
    if isinstance(parts, Unreadable) and form.how_to not in parts.problems:
        # Whoever wrote it may not have been told how: the artifact was of
        # another type until now.
        return Unreadable((*parts.problems, form.how_to))
    return parts


def _copied(
    forms: Mapping[ArtifactType, ArtifactForm],
    at: ArtifactAt,
    change: JsonObject,
    new_id: NewPartId,
) -> _Edits:
    """Give a second tab like this one, right after it."""
    named, tabs = _said(change, "part"), tabs_of(at)
    # The only tab there is needs no name.
    tab = tabs[0] if named is None and len(tabs) == 1 else tab_holding(at, named)
    if tab is None:
        return _no("copy_tab needs the part of a tab.")
    name = _free_name(at, change, tab.name)
    if isinstance(name, Unreadable):
        return name
    copy = Tab(new_id(), name, tab.type)
    parts = copied(tab_view(at, tab), forms[tab.type].words, new_id)
    return (tab_part(copy, tab.part_id), *into_tab(parts, copy.part_id))


def _named(at: ArtifactAt, change: JsonObject) -> _Edits:
    named = _said(change, "part")
    part = next((each for each in at.parts if each.part_id == named), None)
    tab = tab_holding(at, named)
    if part is None or tab is None or tab.part_id != named:
        return _no("name_tab needs the part of a tab, and name.")
    others = replace(at, parts=tuple(each for each in at.parts if each != part))
    name = _fit(others, _said(change, "name") or "")
    if isinstance(name, Unreadable):
        return name
    if name == part.name:
        return ()
    return (ShapePart(part.part_id, at.version, name, part.settings),)


def _free_name(at: ArtifactAt, change: JsonObject, like: str) -> str | Unreadable:
    """Give the name that was said, or `like` with the first number that is free."""
    said = _said(change, "name")
    if said is not None:
        return _fit(at, said)
    base = like[: LONGEST_NAME - len(f" {MOST_TABS + 1}")]
    taken = {tab.name.casefold() for tab in tabs_of(at)}
    names = (f"{base} {number}" for number in count(2))
    return next(name for name in names if name.casefold() not in taken)


def _fit(at: ArtifactAt, said: str) -> str | Unreadable:
    """Give the name as it is kept. No two tabs have one: a formula goes by it."""
    name = " ".join(said.split())
    if not is_tab_name(name):
        return _no(NEEDS_A_NAME)
    if name.casefold() in {tab.name.casefold() for tab in tabs_of(at)}:
        return _no(f'There is a tab named "{name}" already.')
    return name


def _said(change: JsonObject, name: str) -> str | None:
    value = change.get(name)
    return value if isinstance(value, str) else None


def _no(why: str) -> Unreadable:
    return Unreadable((why,))
