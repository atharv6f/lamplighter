"""Lays your settings over ours, and works out what you changed.

An installed app holds our settings and can't be written to, so yours are in a
file of their own that holds only what differs. `laid_over` gives the settings
that count. `changes_from` is the way back: it gives the smallest file that,
laid over ours, is the settings you want.

Tables are compared key by key. A list of tables that each have a name or an
id, such as the models, is compared entry by entry: yours takes the place of
ours with the same name, or comes after ours. Any other value is taken whole.

What you took away is named under `removed`, since a setting of ours that is
only missing from your file must stay. Each is the keys that lead to it, and
for an entry of a list its name last.
"""

from collections.abc import Mapping, Sequence
from typing import Any, cast

from lamplighter.adapters import same_toml

REMOVED = "removed"
# Lists that are yours as a whole, because you put their entries in an order
# of your own.
WHOLE = "whole"
_NAMES = ("name", "id")

type Doc = dict[str, Any]
type _Keys = tuple[str, ...]


def laid_over(ours: Doc, yours: Doc) -> Doc:
    """Give our settings with your changes in them.

    Raises ValueError when `removed` or `whole` isn't a list of lists of keys.
    """
    removed = _paths(yours, REMOVED)
    whole = _paths(yours, WHOLE)
    changes = {k: v for k, v in yours.items() if k not in (REMOVED, WHOLE)}
    return _over(ours, changes, (), _Marks(removed, whole))


def changes_from(ours: Doc, wanted: Doc) -> Doc:
    """Give the changes that make our settings the ones wanted."""
    marks = _Marks(set(), set())
    changes = _changes(ours, wanted, (), marks)
    for name, paths in ((REMOVED, marks.removed), (WHOLE, marks.whole)):
        if paths:
            changes = {name: [list(path) for path in sorted(paths)], **changes}
    return changes


class _Marks:
    def __init__(self, removed: set[_Keys], whole: set[_Keys]) -> None:
        self.removed = removed
        self.whole = whole


def _over(ours: Doc, yours: Doc, at: _Keys, marks: _Marks) -> Doc:
    after: Doc = {}
    for key in [*ours, *(key for key in yours if key not in ours)]:
        path = (*at, key)
        if key not in yours:
            if path not in marks.removed:
                after[key] = _without(ours[key], path, marks)
        elif key not in ours:
            after[key] = yours[key]
        else:
            after[key] = _value_over(ours[key], yours[key], path, marks)
    return after


def _without(value: Any, path: _Keys, marks: _Marks) -> Any:
    # A table or a list you only took something out of.
    plain: object = value
    if isinstance(plain, dict):
        return _over(cast(Doc, plain), {}, path, marks)
    entries = _named(plain)
    if entries is None:
        return value
    return [e for name, e in entries.items() if (*path, name) not in marks.removed]


def _value_over(ours: object, yours: object, path: _Keys, marks: _Marks) -> object:
    if _both_tables(ours, yours):
        return _over(cast(Doc, ours), cast(Doc, yours), path, marks)
    mine, theirs = _named(yours), _named(ours)
    if path in marks.whole or mine is None or theirs is None:
        return yours
    kept = {
        name: mine.get(name, entry)
        for name, entry in theirs.items()
        if (*path, name) not in marks.removed
    }
    return list({**kept, **mine}.values())


def _both_tables(ours: object, yours: object) -> bool:
    return isinstance(ours, dict) and isinstance(yours, dict)


def _changes(ours: Doc, wanted: Doc, at: _Keys, marks: _Marks) -> Doc:
    marks.removed |= {(*at, key) for key in ours if key not in wanted}
    changes: Doc = {}
    for key, value in wanted.items():
        path = (*at, key)
        if key in ours and same_toml(ours[key], value):
            continue
        if key not in ours:
            changes[key] = value
        else:
            _value_changes(ours[key], value, path, marks, changes)
    return changes


def _value_changes(
    ours: object, value: object, path: _Keys, marks: _Marks, changes: Doc
) -> None:
    if not _both_tables(ours, value):
        _list_changes(ours, value, path, marks, changes)
        return
    inner = _changes(cast(Doc, ours), cast(Doc, value), path, marks)
    if inner:
        changes[path[-1]] = inner


def _list_changes(
    ours: object, value: object, path: _Keys, marks: _Marks, changes: Doc
) -> None:
    mine, theirs = _named(value), _named(ours)
    if mine is None or theirs is None:
        changes[path[-1]] = value
        if mine is not None:
            # Never joined by name later, once ours has names too.
            marks.whole.add(path)
        return
    in_our_order = [name for name in theirs if name in mine]
    if list(mine) != in_our_order + [name for name in mine if name not in theirs]:
        changes[path[-1]] = value
        marks.whole.add(path)
        return
    marks.removed |= {(*path, name) for name in theirs if name not in mine}
    own = [
        entry
        for name, entry in mine.items()
        if name not in theirs or not same_toml(theirs[name], entry)
    ]
    if own:
        changes[path[-1]] = own


def _named(value: object) -> Mapping[str, Any] | None:
    # The entries by their names, or None when they don't all have one of
    # their own. An empty list is one with no entry.
    if not isinstance(value, list):
        return None
    entries = cast(list[object], value)
    for key in _NAMES:
        found: dict[str, Any] = {}
        for entry in entries:
            name = cast(Doc, entry).get(key) if isinstance(entry, dict) else None
            if isinstance(name, str):
                found[name] = entry
        if len(found) == len(entries):
            return found
    return None


def _paths(yours: Doc, name: str) -> set[_Keys]:
    given: object = yours.get(name, [])
    if not isinstance(given, list):
        raise ValueError(f"{name} must be a list of lists of keys")
    found: set[_Keys] = set()
    for each in cast(list[object], given):
        keys = cast(Sequence[object], each) if isinstance(each, list) else ()
        words = tuple(key for key in keys if isinstance(key, str))
        if not words or len(words) != len(keys):
            raise ValueError(f"{name} must be a list of lists of keys")
        found.add(words)
    return found
