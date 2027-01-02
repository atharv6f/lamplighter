"""Changes one table of a TOML file and keeps every other byte.

Python's library reads TOML and does not write it, and a settings file is
yours: its comments and its order are kept. So a change rewrites only the
lines of the keys that change, and nothing outside the one table. The
tables changed are a table's own keys, such as `[service]`, and one entry
of an array of tables, such as one `[[code.repos]]`.

A table's lines are found by their headers. Then the whole new text is read
back, and unless it reads as the old file with that one table changed, the
change is refused and the text stays as it was. So a file whose table cannot
be found for sure, such as one that writes the table inline or with dotted
keys, is refused, never changed by a guess.

Only one byte outside the table can change: a text whose last line has no
line end gets one, when a table or an entry is added after it.

A table's own keys are those with a plain value: a string, a whole number, a
number with a point, true or false, or a list of these. Its sub-tables and
its inline tables are not its own keys, and a change keeps them as they are.
Only a table or an entry that is new may be given one, which is then written
inline.
"""

import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from lamplighter.ports import Failure

type TomlPlain = (
    str | int | float | bool | Sequence[TomlPlain] | Mapping[str, TomlPlain]
)
type TomlTable = Mapping[str, TomlPlain]
type TablePath = tuple[str, ...]
# A file as Python's library reads it.
type _Doc = dict[str, Any]

_SOURCE = "toml_tables"
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
# Characters a basic string may not hold as they are. A tab may, but an
# escaped one reads the same and cannot be mistaken for spaces.
_ESCAPED = re.compile(r'[\x00-\x1f\x7f"\\]')
_SHORT_ESCAPES = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}
_SURROGATE = re.compile(r"[\ud800-\udfff]")


@dataclass(frozen=True, slots=True)
class _Header:
    """A table header line: where it is, the keys it names, and its kind."""

    at: int
    keys: TablePath
    array: bool


@dataclass(frozen=True, slots=True)
class _Statement:
    """One `key = value` in a table's body, over one line or more."""

    start: int
    end: int
    key: str
    value: object


def with_table(text: str, path: TablePath, value: TomlTable) -> str | Failure:
    """Give the text with the own keys of the table at `path` set to `value`.

    A key the table has and `value` does not is taken out, and one `value`
    adds goes after the table's last key. A table with no header of its own
    is added at the end of the text. A key in `value` that names one of the
    table's sub-tables is refused.
    """
    read = _read(text, value)
    if isinstance(read, Failure):
        return read
    expected = _table_set(read, path, value)
    if isinstance(expected, Failure):
        return expected
    lines = text.splitlines(keepends=True)
    headers = _headers(lines)
    own = [h for h in headers if h.keys == path and not h.array]
    if not own:
        changed = _added(lines, len(lines), _header_line(path, array=False), value)
    else:
        changed = _with_own_keys(lines, _body(headers, own[0], len(lines)), value)
    return _checked(changed, expected)


def with_entry(
    text: str, path: TablePath, index: int, value: TomlTable
) -> str | Failure:
    """Give the text with entry `index` of the array of tables at `path` set.

    An index one past the last entry adds an entry after the last one, or
    at the end of the text when there is none. The entry's own keys change
    as `with_table` changes a table's.
    """
    read = _read(text, value)
    if isinstance(read, Failure):
        return read
    lines = text.splitlines(keepends=True)
    headers = _headers(lines)
    entries = [h for h in headers if h.keys == path and h.array]
    array = _array_at(read, path)
    if isinstance(array, Failure):
        return array
    if len(entries) != len(array):
        return _unsure(path)
    if not 0 <= index <= len(array):
        return _no_entry(path, index)
    expected = _entry_set(read, path, index, value)
    if isinstance(expected, Failure):
        return expected
    header = _header_line(path, array=True)
    if index < len(entries):
        changed = _with_own_keys(
            lines, _body(headers, entries[index], len(lines)), value
        )
    elif entries:
        end = _block_end(headers, entries[-1], len(lines))
        changed = _added(lines, _last_content(lines, end), header, value)
    else:
        changed = _added(lines, len(lines), header, value)
    return _checked(changed, expected)


def with_entry_inserted(
    text: str, path: TablePath, index: int, value: TomlTable
) -> str | Failure:
    """Give the text with a new entry put before entry `index` of the array at `path`.

    The new entry goes above the comment lines written right above that
    entry's header, so each comment stays with the entry it is about. An
    index one past the last entry adds it after the last, as `with_entry`
    does.
    """
    read = _read(text, value)
    if isinstance(read, Failure):
        return read
    lines = text.splitlines(keepends=True)
    headers = _headers(lines)
    entries = [h for h in headers if h.keys == path and h.array]
    array = _array_at(read, path)
    if isinstance(array, Failure):
        return array
    if len(entries) != len(array):
        return _unsure(path)
    if index == len(array):
        return with_entry(text, path, index, value)
    if not 0 <= index < len(array):
        return _no_entry(path, index)
    expected = _copied(read)
    parent = _parent(expected, path)
    if isinstance(parent, Failure):
        return parent
    cast(list[object], parent[path[-1]]).insert(index, dict(value))
    at = _comments_above(lines, entries[index].at)
    # The new entry's header, its keys and a blank line. Entry `index`
    # follows, so the line above `at` ends with a line end already.
    written = [_header_line(path, array=True)]
    written.extend(_key_line(key, plain) for key, plain in value.items())
    return _checked([*lines[:at], *written, "\n", *lines[at:]], expected)


def _comments_above(lines: Sequence[str], at: int) -> int:
    # The first of the comment lines right above a header, with no blank
    # line between them and it.
    while at > 0 and lines[at - 1].strip().startswith("#"):
        at -= 1
    return at


def without_entry(text: str, path: TablePath, index: int) -> str | Failure:
    """Give the text with entry `index` of the array of tables at `path` gone.

    The entry's header, its keys and its own sub-tables go. The comments and
    blank lines above its header and after its last key stay, as they may be
    about what is around it.
    """
    read = _parsed(text)
    if isinstance(read, Failure):
        return read
    lines = text.splitlines(keepends=True)
    headers = _headers(lines)
    entries = [h for h in headers if h.keys == path and h.array]
    array = _array_at(read, path)
    if isinstance(array, Failure):
        return array
    if len(entries) != len(array):
        return _unsure(path)
    if not 0 <= index < len(array):
        return _no_entry(path, index)
    entry = entries[index]
    end = _last_content(lines, _block_end(headers, entry, len(lines)))
    changed = lines[: entry.at] + lines[end:]
    return _checked(changed, _entry_removed(read, path, index, headers))


def toml_text(doc: TomlTable) -> str:
    """Give a whole TOML file that reads as `doc`, with no comment in it.

    Each table, and each entry of a list of tables, has a header of its own,
    so the changes above find it.
    """
    return "".join(_table_lines(doc, ())).lstrip("\n")


def _table_lines(table: TomlTable, path: TablePath) -> list[str]:
    # A table's own keys come before its first sub-table, as TOML wants.
    lines = [_key_line(k, v) for k, v in table.items() if not _has_header(v)]
    for key, value in table.items():
        if not _has_header(value):
            continue
        inner = (*path, key)
        array = not isinstance(value, Mapping)
        entries = cast(Sequence[TomlTable], value if array else [value])
        for entry in entries:
            lines += ["\n", _header_line(inner, array), *_table_lines(entry, inner)]
    return lines


def _has_header(value: TomlPlain) -> bool:
    if isinstance(value, Mapping):
        return True
    return (
        isinstance(value, list | tuple)
        and bool(value)
        and all(isinstance(item, Mapping) for item in value)
    )


def _read(text: str, value: TomlTable) -> _Doc | Failure:
    # The value is asked about before any line is written, so the writing
    # itself cannot fail part way.
    refused = _not_text(value)
    return refused if refused is not None else _parsed(text)


def _not_text(value: TomlTable) -> Failure | None:
    # A lone surrogate is a Python string but no UTF-8 text, so the file
    # could not be saved with it.
    if any(_SURROGATE.search(word) for word in _words(value)):
        return _failure("A key or a string holds a character that is not text.")
    return None


def _parsed(text: str) -> _Doc | Failure:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return _failure(f"The file is not TOML that can be read: {error}.")


def _words(value: TomlTable | TomlPlain) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        items = value.items()
        return [w for key, item in items for w in [key, *_words(item)]]
    if isinstance(value, Sequence):
        return [w for item in value for w in _words(item)]
    return []


def _headers(lines: Sequence[str]) -> list[_Header]:
    # A line that reads as a header on its own is taken as one. A line inside
    # a string or a list that happens to read so is caught by the check of
    # the whole text after the change.
    found: list[_Header] = []
    for at, line in enumerate(lines):
        if not line.lstrip().startswith("["):
            continue
        try:
            named = tomllib.loads(line)
        except tomllib.TOMLDecodeError:
            continue
        header = _named_keys(named)
        if header is not None:
            found.append(_Header(at, header[0], header[1]))
    return found


def _named_keys(named: _Doc) -> tuple[TablePath, bool] | None:
    # A header alone reads as one chain of keys ending in an empty table,
    # or, for an array of tables, a list of one empty table.
    keys: list[str] = []
    node: Any = named
    while isinstance(node, dict) and len(cast(_Doc, node)) == 1:
        key, node = next(iter(cast(_Doc, node).items()))
        keys.append(key)
    if node == {} and keys:
        return tuple(keys), False
    if node == [{}] and keys:
        return tuple(keys), True
    return None


def _body(headers: Sequence[_Header], header: _Header, count: int) -> range:
    # A table's own lines run from its header to the next header of any kind.
    later = [h.at for h in headers if h.at > header.at]
    return range(header.at, later[0] if later else count)


def _block_end(headers: Sequence[_Header], entry: _Header, count: int) -> int:
    # An entry's block holds its sub-tables too: it ends at the next header
    # that is not under it, the next entry of the same array included.
    for later in headers:
        under = later.keys[: len(entry.keys)] == entry.keys
        if later.at > entry.at and not (under and len(later.keys) > len(entry.keys)):
            return later.at
    return count


def _last_content(lines: Sequence[str], end: int) -> int:
    # The line after the block's last key: the comments and blank lines below
    # it are left where they are.
    while end > 0 and _is_blank_or_comment(lines[end - 1]):
        end -= 1
    return end


def _is_blank_or_comment(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def _statements(lines: Sequence[str], body: range) -> list[_Statement] | Failure:
    # Each statement is the fewest whole lines that read as TOML, so a list
    # or a string written over several lines is one statement.
    found: list[_Statement] = []
    start = body.start + 1
    while start < body.stop:
        if _is_blank_or_comment(lines[start]):
            start += 1
            continue
        statement = _statement_at(lines, start, body.stop)
        if statement is None:
            return _failure(f"Line {start + 1} could not be read as one key.")
        found.append(statement)
        start = statement.end
    return found


def _statement_at(lines: Sequence[str], start: int, stop: int) -> _Statement | None:
    for end in range(start + 1, stop + 1):
        try:
            read = tomllib.loads("".join(lines[start:end]))
        except tomllib.TOMLDecodeError:
            continue
        if len(read) != 1:
            return None
        key, value = next(iter(read.items()))
        return _Statement(start, end, key, value)
    return None


def _with_own_keys(
    lines: list[str], body: range, value: TomlTable
) -> list[str] | Failure:
    # The caller has checked that no key of `value` names a sub-table.
    statements = _statements(lines, body)
    if isinstance(statements, Failure):
        return statements
    had = {s.key for s in statements}
    new = {key: plain for key, plain in value.items() if key not in had}
    after = statements[-1].end if statements else body.start + 1
    # The new keys go in first, below every statement, and then the
    # statements change from the last up, so each one's line numbers hold.
    changed = _inserted(list(lines), after, new, before=[])
    for statement in reversed(statements):
        if not _is_plain(statement.value):
            continue
        if statement.key not in value:
            changed[statement.start : statement.end] = []
        elif not same_toml(statement.value, value[statement.key]):
            written = _key_line(statement.key, value[statement.key])
            changed[statement.start : statement.end] = [written]
    return changed


def _added(lines: list[str], at: int, header: str, value: TomlTable) -> list[str]:
    # A blank line, then the new table's header and its keys.
    return _inserted(lines, at, value, before=["\n", header])


def _inserted(
    lines: list[str], at: int, value: TomlTable, before: list[str]
) -> list[str]:
    written = [_key_line(key, plain) for key, plain in value.items()]
    if not written and not before:
        return lines
    if at > 0 and not lines[at - 1].endswith("\n"):
        # The text's last line had no line end, and a key now follows it.
        lines = [*lines[: at - 1], lines[at - 1] + "\n", *lines[at:]]
    if at == 0 and before:
        # No blank line above a table that opens the text.
        before = before[1:]
    return [*lines[:at], *before, *written, *lines[at:]]


def _header_line(path: TablePath, array: bool) -> str:
    keys = ".".join(_key_text(key) for key in path)
    return f"[[{keys}]]\n" if array else f"[{keys}]\n"


def _key_line(key: str, value: TomlPlain) -> str:
    return f"{_key_text(key)} = {_value_text(value)}\n"


def _key_text(key: str) -> str:
    return key if _BARE_KEY.fullmatch(key) else _string_text(key)


def _value_text(value: TomlPlain) -> str:
    # True and False are whole numbers to Python, so they are asked first.
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        # Python's own form, such as 3.0, 1e+16, inf or nan, is TOML's.
        return repr(value)
    if isinstance(value, str):
        return _string_text(value)
    if isinstance(value, Mapping):
        items = (f"{_key_text(k)} = {_value_text(item)}" for k, item in value.items())
        return f"{{ {', '.join(items)} }}"
    return f"[{', '.join(_value_text(item) for item in value)}]"


def _string_text(value: str) -> str:
    return '"' + _ESCAPED.sub(_escape, value) + '"'


def _escape(found: re.Match[str]) -> str:
    character = found.group()
    if character in _SHORT_ESCAPES:
        return _SHORT_ESCAPES[character]
    if character in '"\\':
        return "\\" + character
    return f"\\u{ord(character):04X}"


def _is_plain(value: object) -> bool:
    # Lists of tables and inline tables are tables, not a table's own keys.
    if isinstance(value, dict):
        return False
    if isinstance(value, list):
        return all(_is_plain(item) for item in cast(list[object], value))
    return True


def same_toml(read: object, wanted: object) -> bool:
    """Say whether two values read from TOML are the same, `1` and `1.0` not being."""
    return _shape(read) == _shape(wanted)


def _shape(value: object) -> object:
    # A form to compare by: 1, 1.0 and true differ, and nan equals nan.
    if isinstance(value, dict):
        items = cast(_Doc, value).items()
        return ("table", frozenset((key, _shape(item)) for key, item in items))
    if isinstance(value, list | tuple):
        return ("list", tuple(_shape(item) for item in cast(Sequence[object], value)))
    if isinstance(value, float):
        return ("float", repr(value))
    return (type(value).__name__, value)


def _table_set(read: _Doc, path: TablePath, value: TomlTable) -> _Doc | Failure:
    expected = _copied(read)
    node: _Doc = expected
    for key in path:
        child = node.setdefault(key, {})
        if not isinstance(child, dict):
            return _unsure(path)
        node = cast(_Doc, child)
    kept = _kept(node, value)
    if isinstance(kept, Failure):
        return kept
    node.clear()
    node.update({**value, **kept})
    return expected


def _array_at(read: _Doc, path: TablePath) -> list[object] | Failure:
    parent = _parent(_copied(read), path)
    if isinstance(parent, Failure):
        return parent
    found = parent.get(path[-1], [])
    if not isinstance(found, list):
        return _unsure(path)
    entries = cast(list[object], found)
    if not all(isinstance(entry, dict) for entry in entries):
        return _unsure(path)
    return entries


def _entry_set(
    read: _Doc, path: TablePath, index: int, value: TomlTable
) -> _Doc | Failure:
    expected = _copied(read)
    parent = _parent(expected, path)
    if isinstance(parent, Failure):
        return parent
    array: list[Any] = parent.setdefault(path[-1], [])
    if index == len(array):
        array.append(dict(value))
        return expected
    kept = _kept(array[index], value)
    if isinstance(kept, Failure):
        return kept
    array[index] = {**value, **kept}
    return expected


def _kept(table: _Doc, value: TomlTable) -> _Doc | Failure:
    # A table's sub-tables and inline tables stay as they are, so `value`
    # may not name one.
    kept = {key: item for key, item in table.items() if not _is_plain(item)}
    if set(kept) & set(value):
        return _failure(f"{sorted(set(kept) & set(value))} name tables, not keys.")
    return kept


def _entry_removed(
    read: _Doc, path: TablePath, index: int, headers: Sequence[_Header]
) -> _Doc:
    # The caller found the array at `path`, so each table above it is one.
    expected = _copied(read)
    _within(expected, path[:-1])[path[-1]].pop(index)
    _pruned(expected, path, headers)
    return expected


def _pruned(expected: _Doc, path: TablePath, headers: Sequence[_Header]) -> None:
    # The last entry gone, the array is gone from the text, and so is each
    # table above it that only that array made and no header of its own did.
    for depth in range(len(path), 0, -1):
        parent = _within(expected, path[: depth - 1])
        key = path[depth - 1]
        has_header = any(h.keys == path[:depth] and not h.array for h in headers)
        if parent[key] or has_header:
            return
        del parent[key]


def _within(doc: _Doc, keys: TablePath) -> _Doc:
    for key in keys:
        doc = doc[key]
    return doc


def _parent(expected: _Doc, path: TablePath) -> _Doc | Failure:
    node: _Doc = expected
    for key in path[:-1]:
        child = node.setdefault(key, {})
        if not isinstance(child, dict):
            return _unsure(path)
        node = cast(_Doc, child)
    return node


def _copied(read: _Doc) -> _Doc:
    return {key: _copied_value(item) for key, item in read.items()}


def _copied_value(value: object) -> object:
    if isinstance(value, dict):
        return _copied(cast(_Doc, value))
    if isinstance(value, list):
        return [_copied_value(item) for item in cast(list[object], value)]
    return value


def _checked(lines: list[str] | Failure, expected: _Doc) -> str | Failure:
    if isinstance(lines, Failure):
        return lines
    text = "".join(lines)
    read = _parsed(text)
    if isinstance(read, Failure) or not same_toml(read, expected):
        return _failure(
            "The table could not be found for sure, so nothing was changed."
        )
    return text


def _unsure(path: TablePath) -> Failure:
    return _failure(f"The table {'.'.join(path)} could not be found for sure.")


def _no_entry(path: TablePath, index: int) -> Failure:
    # The caller read the file before, and it has changed since.
    return _failure(f"{'.'.join(path)} has no entry {index}.")


def _failure(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
