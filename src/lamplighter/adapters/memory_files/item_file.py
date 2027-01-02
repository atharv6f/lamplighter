"""An item's file: a header of `key: value` lines between two `---`, then the fact.

The header's last lines are `change: ` and one change of the item each, as
JSON, oldest first. They sit in the item's own file so that one rename saves
an item together with who changed it.

Pure. `parse(render(item, changes), item.id)` gives both back for every item
that `item_problem` passes and every list its writes make. The reader checks the
header's rules and the port's item rules, never the gate's: a hand edit
bypasses the gate on purpose, and `lamplighter memory check` reports what it
lets through.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from lamplighter.ports import (
    ChangeWord,
    MemoryItem,
    ThingChange,
    ThingName,
    by_from_json,
    by_json,
    item_problem,
    read_saved_json,
)

_FENCE = "---"
_LINE = re.compile(r"([a-z_]+): (.*)")
_NUMBER = re.compile(r"[0-9]{1,18}")
_TEXT = re.compile(r'"((?:[^"\\]|\\["\\])*)"')
_ESCAPE = re.compile(r'\\(["\\])')
# The header's keys, in the order they are written: the item's fields but
# its text, which is the body.
_KEYS = (
    "v",
    "id",
    "type",
    "status",
    "source",
    "via",
    "tainted",
    "kept_here",
    "session_id",
    "reply_seq",
    "call_index",
    "quote",
    "replaces",
    "replaced_by",
    "created_at",
    "confirmed_at",
    "changed_at",
    "reason",
)
_REQUIRED = (
    "v",
    "id",
    "type",
    "status",
    "source",
    "via",
    "tainted",
    "kept_here",
    "created_at",
    "confirmed_at",
    "changed_at",
    "reason",
)
_WHOLE = frozenset({"v", "reply_seq", "call_index"})
# A file written before the field had this name says `private`.
_FIRST_NAMES = {"private": "kept_here"}
_YES_NO = frozenset({"tainted", "kept_here"})

_CHANGE = "change: "
_CHANGE_WORDS: Mapping[str, ChangeWord] = {
    "made": "made",
    "changed": "changed",
    "deleted": "deleted",
    "brought_back": "brought_back",
    "emptied": "emptied",
}

type _Value = int | bool | str


@dataclass(frozen=True, slots=True)
class ItemFile:
    """What one file holds: the item, and what changed of it, oldest first."""

    item: MemoryItem
    changes: tuple[ThingChange, ...]


def render(item: MemoryItem, changes: tuple[ThingChange, ...]) -> str:
    """Give the file's text: the item's fields, its changes, then the fact."""
    lines = [_FENCE]
    for key in _KEYS:
        value = cast(_Value | None, getattr(item, key))
        if value is not None:
            lines.append(f"{key}: {_written(value)}")
    lines += [_CHANGE + _change_text(change) for change in changes]
    lines += [_FENCE, item.text]
    return "\n".join(lines) + "\n"


def parse(text: str, item_id: str) -> ItemFile | str:
    """Read an item from its file's text, or give the first rule the text breaks.

    `item_id` is the id the file's name gives, which its `id` must equal.
    """
    lines = text.splitlines()
    if not lines or lines[0] != _FENCE:
        return "no header"
    try:
        close = lines.index(_FENCE, 1)
    except ValueError:
        return "header not closed"
    fields = [line for line in lines[1:close] if not line.startswith(_CHANGE)]
    header = _header(fields)
    if isinstance(header, str):
        return header
    body = "\n".join(lines[close + 1 :]).strip("\n")
    item = _item(header, body, item_id)
    if isinstance(item, str):
        return item
    written = [line for line in lines[1:close] if line.startswith(_CHANGE)]
    try:
        changes = tuple(
            _change(line.removeprefix(_CHANGE), item_id) for line in written
        )
    except (ValueError, RecursionError):
        # A line nested without end is damage too, and no reason to read nothing.
        return "bad change"
    return ItemFile(item, changes)


def _change_text(change: ThingChange) -> str:
    # In ASCII, so no character in a name can break the header's line.
    return json.dumps(
        {
            "what": change.what,
            "at": change.at,
            "by": by_json(change.by),
            "before": change.before,
            "after": change.after,
        },
        separators=(",", ":"),
    )


def _change(text: str, item_id: str) -> ThingChange:
    """Read one change. Raises ValueError for text this file never wrote."""
    match read_saved_json(text):
        case {
            "what": str(word),
            "at": str(at),
            "by": by,
            "before": (dict() | None) as before,
            "after": (dict() | None) as after,
        } if word in _CHANGE_WORDS:
            thing = ThingName("fact", item_id)
            what = _CHANGE_WORDS[word]
            return ThingChange(thing, what, at, by_from_json(by), before, after)
        case _:
            raise ValueError("not a change of an item")


def _written(value: _Value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _header(lines: list[str]) -> dict[str, _Value] | str:
    found: dict[str, _Value] = {}
    for number, line in enumerate(lines, start=2):
        matched = _LINE.fullmatch(line)
        if matched is None:
            return f"bad line {number}"
        name, written = matched.groups()
        key = _FIRST_NAMES.get(name, name)
        if key not in _KEYS:
            return f"unknown key {key}"
        if key in found:
            return f"key {key} twice"
        value = _value(written)
        if value is None:
            return f"bad value for {key}"
        found[key] = value
    return found


def _value(written: str) -> _Value | None:
    if written in ("true", "false"):
        return written == "true"
    if _NUMBER.fullmatch(written):
        return int(written)
    quoted = _TEXT.fullmatch(written)
    if quoted is None:
        return None
    return _ESCAPE.sub(r"\1", quoted.group(1))


def _item(header: dict[str, _Value], body: str, item_id: str) -> MemoryItem | str:
    for key in _REQUIRED:
        if key not in header:
            return f"missing {key}"
    for key, value in header.items():
        if _wrong_kind(key, value):
            return f"bad {key}"
    # Each value's kind was checked above, and item_problem checks the rest.
    fields: dict[str, Any] = {key: header.get(key) for key in _KEYS}
    item = MemoryItem(text=body, **fields)
    problem = item_problem(item)
    if problem is not None:
        return problem
    if item.id != item_id:
        return "bad id"
    return item


def _wrong_kind(key: str, value: _Value) -> bool:
    # A bool is an int in Python, so each kind is checked exactly.
    if key in _YES_NO:
        return type(value) is not bool
    if key in _WHOLE:
        return type(value) is not int
    return type(value) is not str
