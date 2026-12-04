"""An item's file: a header of `key: value` lines between two `---`, then the fact.

Pure. `parse(render(item), item.id)` gives the item back for every item
that `item_problem` passes. The reader checks the header's rules and the
port's item rules, never the gate's: a hand edit bypasses the gate on
purpose, and `lamplighter memory check` reports what it lets through.
"""

import re
from typing import Any, cast

from lamplighter.ports import MemoryItem, item_problem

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
    "private",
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
    "private",
    "created_at",
    "confirmed_at",
    "changed_at",
    "reason",
)
_WHOLE = frozenset({"v", "reply_seq", "call_index"})
_YES_NO = frozenset({"tainted", "private"})

type _Value = int | bool | str


def render(item: MemoryItem) -> str:
    """Give the file's text: the header in the order of the fields, then the fact."""
    lines = [_FENCE]
    for key in _KEYS:
        value = cast(_Value | None, getattr(item, key))
        if value is not None:
            lines.append(f"{key}: {_written(value)}")
    lines += [_FENCE, item.text]
    return "\n".join(lines) + "\n"


def parse(text: str, item_id: str) -> MemoryItem | str:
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
    header = _header(lines[1:close])
    if isinstance(header, str):
        return header
    body = "\n".join(lines[close + 1 :]).strip("\n")
    return _item(header, body, item_id)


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
        key, written = matched.groups()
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
