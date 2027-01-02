"""Reads and writes the header of a skill's SKILL.md, in a small form of YAML. Pure.

The small form is what a header needs and no more: one `key: value` a
line, with the value plain or in quotes, and one `metadata:` map of such
lines under it. Anything outside it is refused, never read another way,
so a header this reads is read the same by any YAML reader.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import is_skill_name

_DELIMITER = "---"
_KEY = re.compile(r"[a-z][a-z0-9-]*")
_METADATA_KEY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_LONGEST_DESCRIPTION = 1_024
_LONGEST_COMPATIBILITY = 500
# The mark of a skill with words that were written after text from outside was
# read. It stands in the file's own metadata, so it goes wherever the text goes:
# into each stored config, back to an earlier text, and through your own edits.
_OUTSIDE_KEY = "written-after-outside-text"
_OUTSIDE_LINE = f'  {_OUTSIDE_KEY}: "yes"'
# The marks of a skill someone else wrote: where it was added from, and the
# author its own text named. They stand in its metadata for the same reason.
_CAME_FROM_KEY = "added-from"
_WRITTEN_BY_KEY = "written-by"
# The mark of a skill you turned off. It is part of the text, so a config says
# by itself which of its skills are used.
_OFF_KEY = "turned-off"
_OFF_LINE = f'  {_OFF_KEY}: "yes"'
# The mark of a skill with words of a chat kept on this Mac. Only a model here reads
# it, until you let it out.
_KEPT_KEY = "kept-on-this-mac"
_KEPT_LINE = f'  {_KEPT_KEY}: "yes"'
_METADATA = "metadata:"
_KEYS = frozenset(
    {"name", "description", "license", "compatibility", "allowed-tools", "metadata"}
)
# YAML's marks for a block, a flow and its separators, an anchor, an
# alias, a tag, a comment, a list item and a key, and its reserved marks.
# A plain value that starts with one is read as something other than text.
_PLAIN_STARTS = (*"|>[]{},&*!#%@`", "- ", "? ")
# Plain values that are YAML marks on their own: a list item, a key, and
# the value and merge keys of YAML 1.1.
_LONE_MARKS = frozenset({"-", "?", "=", "<<"})
# Plain words and numbers that YAML reads as something other than text,
# and the signs, points and underscores that some YAML readers take for
# the start of a number and then fail on.
_NOT_TEXT = re.compile(
    r"(~|null|true|false|yes|no|on|off|y|n|[-+]?[0-9._:]*[0-9][0-9a-fA-FxXoO._:+-]*"
    r"|[-+]?[._][0-9._]*|[-+]?\.(inf|nan))",
    re.IGNORECASE,
)
# A date and a time, which YAML 1.1 reads as a timestamp. A date alone is
# a number to the pattern above.
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}([Tt]| +)[0-9]{1,2}:[0-9]{2}:[0-9]{2}"
    r"(\.[0-9]*)? *(Z|[-+][0-9]{1,2}(:[0-9]{2})?)?"
)
# A tab, a control character, a line break YAML 1.1 reads that Python's
# split does not, a byte order mark, and the two characters YAML never
# takes. Any of them could make a YAML reader read the line another way.
_NOT_IN_A_LINE = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]")


@dataclass(frozen=True, slots=True)
class SkillFile:
    """A SKILL.md read whole: the header values the harness uses, and the body.

    `outside` says some of its words were written after a chat had read text
    from outside, as its metadata says. `came_from` is where a skill someone
    else wrote was added from, and None for any other, and `written_by` the
    author that skill's own text named. `on` is False for a skill you turned
    off, and `kept_here` says that only a model on this Mac may read it.
    """

    name: str
    description: str
    body: str
    outside: bool = False
    came_from: str | None = None
    written_by: str | None = None
    on: bool = True
    kept_here: bool = False


def read_skill_file(text: str) -> SkillFile | str:
    """Give the header's name and description and the body, or why the header is bad.

    The file starts with a line that is exactly `---`, and the header runs
    to the next such line. The body is everything after it. The checks of
    each key are those of the Agent Skills specification.
    """
    lines = text.split("\n")
    if _line(lines[0]) != _DELIMITER:
        return "SKILL.md does not start with a line that is ---"
    ends = [
        place for place in range(1, len(lines)) if _line(lines[place]) == _DELIMITER
    ]
    if not ends:
        return "the header of SKILL.md has no closing line ---"
    read = _read_lines([_line(line) for line in lines[1 : ends[0]]])
    if isinstance(read, str):
        return read
    values, metadata = read
    problem = _key_problem(values)
    if problem is not None:
        return problem
    body = "\n".join(lines[ends[0] + 1 :])
    return SkillFile(
        values["name"],
        values["description"],
        body,
        outside=metadata.get(_OUTSIDE_KEY) == "yes",
        came_from=metadata.get(_CAME_FROM_KEY),
        written_by=metadata.get(_WRITTEN_BY_KEY),
        on=metadata.get(_OFF_KEY) != "yes",
        kept_here=metadata.get(_KEPT_KEY) == "yes",
    )


def skill_file_text(
    name: str, description: str, body: str, other: Sequence[str] = ()
) -> str:
    """Give a whole SKILL.md: a header of the name, description and `other`, a body.

    `other` are header lines kept from an earlier text, as
    `other_header_lines` gives them. The description is always in double
    quotes, so a value YAML would read as something other than text is
    still text, and no character of it is read as one of YAML's marks.
    """
    header = [_DELIMITER, f"name: {name}", f"description: {_quoted(description)}"]
    return "\n".join([*header, *other, _DELIMITER, body])


def others_header_lines(came_from: str, written_by: str | None) -> tuple[str, ...]:
    """Give the header lines that mark a skill as one someone else wrote.

    Its words are text from outside, so it has that mark too.
    """
    lines = [_METADATA, _OUTSIDE_LINE, f"  {_CAME_FROM_KEY}: {_quoted(came_from)}"]
    if written_by is not None:
        lines.append(f"  {_WRITTEN_BY_KEY}: {_quoted(written_by)}")
    return tuple(lines)


def other_header_lines(text: str) -> tuple[str, ...]:
    """Give the header lines of a SKILL.md that reads, but its name and description.

    They are its other keys, such as its license and its metadata map, in
    their order, so an edit of the name and description keeps them.
    """
    lines = text.split("\n")
    return tuple(
        line
        for line in lines[1 : _header_end(lines)]
        if not line.startswith(("name:", "description:"))
    )


def with_outside_mark(text: str) -> str:
    """Give a SKILL.md that reads with the mark of words written after outside text.

    A file that has the mark is given as it is.
    """
    return _with_mark(text, _OUTSIDE_LINE)


def turned_off(text: str) -> str:
    """Give a SKILL.md that reads with the mark of a skill you turned off.

    A file that has the mark is given as it is.
    """
    return _with_mark(text, _OFF_LINE)


def turned_on(text: str) -> str:
    """Give a SKILL.md that reads without the mark of a skill you turned off.

    A metadata map that held only the mark goes with it, so turning a skill
    off and on again gives back the same text. A file without the mark is
    given as it is.
    """
    return _without_mark(text, _OFF_LINE)


def with_kept_mark(text: str) -> str:
    """Give a SKILL.md that reads with the mark of a skill kept on this Mac.

    A file that has the mark is given as it is.
    """
    return _with_mark(text, _KEPT_LINE)


def let_out(text: str) -> str:
    """Give a SKILL.md that reads without the mark of a skill kept on this Mac."""
    return _without_mark(text, _KEPT_LINE)


def _without_mark(text: str, mark: str) -> str:
    if mark not in text:
        return text
    lines = text.split("\n")
    end = _header_end(lines)
    if not any(_line(line).rstrip() == mark for line in lines[1:end]):
        return text
    header = [line for line in lines[1:end] if _line(line).rstrip() != mark]
    kept = [
        line
        for place, line in enumerate(header)
        if _line(line).rstrip() != _METADATA
        or (place + 1 < len(header) and header[place + 1].startswith("  "))
    ]
    return "\n".join([lines[0], *kept, *lines[end:]])


def name_problem(name: str) -> str | None:
    """Say why a skill name breaks the rule, or None when it keeps it."""
    if not is_skill_name(name):
        return (
            f"the name {name!r} is not 1 to 64 of a-z, 0-9 and -, with no - at the"
            " start or the end and no --"
        )
    return None


def _with_mark(text: str, mark: str) -> str:
    lines = text.split("\n")
    header = [_line(line).rstrip() for line in lines[1 : _header_end(lines)]]
    if mark in header:
        return text
    if _METADATA in header:
        place = header.index(_METADATA) + 2
        return "\n".join([*lines[:place], mark, *lines[place:]])
    end = _header_end(lines)
    return "\n".join([*lines[:end], _METADATA, mark, *lines[end:]])


def _quoted(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _header_end(lines: Sequence[str]) -> int:
    # The place of the line that closes the header of a file that reads.
    return next(
        place for place in range(1, len(lines)) if _line(lines[place]) == _DELIMITER
    )


def _line(line: str) -> str:
    # A file saved with Windows line breaks ends each line in a carriage return.
    return line.removesuffix("\r")


def _read_lines(lines: list[str]) -> tuple[dict[str, str], dict[str, str]] | str:
    # The header's own keys, and those of its metadata map.
    values: dict[str, str] = {}
    metadata: dict[str, str] = {}
    in_metadata = False
    for line in lines:
        if _NOT_IN_A_LINE.search(line) is not None:
            return "a header line holds a tab or a control character"
        if not line.strip(" "):
            continue
        if in_metadata and line.startswith("  "):
            problem = _metadata_line(line[2:], metadata)
            if problem is not None:
                return problem
            continue
        in_metadata = line.rstrip() == _METADATA
        problem = _top_line(line, values)
        if problem is not None:
            return problem
    return values, metadata


def _metadata_line(line: str, seen: dict[str, str]) -> str | None:
    read = _key_value(line, _METADATA_KEY, "metadata.")
    if isinstance(read, str):
        return read
    if _not_text(read[0]):
        return f"the metadata key {read[0]} is one YAML may not read as plain text"
    if read[0] in seen:
        return f"the header has metadata.{read[0]} twice"
    seen[read[0]] = read[1]
    return None


def _top_line(line: str, values: dict[str, str]) -> str | None:
    if line.rstrip() == _METADATA:
        if "metadata" in values:
            return "the header has metadata twice"
        values["metadata"] = ""
        return None
    read = _key_value(line, _KEY, "")
    if isinstance(read, str):
        return read
    key, value = read
    if key == "metadata":
        return "metadata must be a map, on the lines under metadata:"
    if key not in _KEYS:
        return f"the header has a key it may not have: {key}"
    if key in values:
        return f"the header has {key} twice"
    values[key] = value
    return None


def _key_value(
    line: str, key_form: re.Pattern[str], prefix: str
) -> tuple[str, str] | str:
    key, colon, rest = line.partition(":")
    if not colon or key_form.fullmatch(key) is None:
        return f"a header line is not key: value: {line[:60]!r}"
    if not rest.startswith(" ") or not rest.strip(" "):
        return f"{prefix}{key} has no value on its line"
    value = _value(rest.strip(" "))
    if value is None:
        return (
            f"{prefix}{key} has a value that YAML may not read as plain text:"
            " put it in double quotes"
        )
    return key, value


def _value(raw: str) -> str | None:
    if raw.startswith('"'):
        return _double_quoted(raw)
    if raw.startswith("'"):
        return _single_quoted(raw)
    plain_ok = (
        not raw.startswith(_PLAIN_STARTS)
        and ": " not in raw
        and " #" not in raw
        and not raw.endswith(":")
        and raw not in _LONE_MARKS
        and not _not_text(raw)
    )
    return raw if plain_ok else None


def _not_text(plain: str) -> bool:
    return (
        _NOT_TEXT.fullmatch(plain) is not None
        or _TIMESTAMP.fullmatch(plain) is not None
    )


def _double_quoted(raw: str) -> str | None:
    if len(raw) < 2 or not raw.endswith('"'):
        return None
    out: list[str] = []
    inner = raw[1:-1]
    place = 0
    while place < len(inner):
        char = inner[place]
        if char == '"':
            return None
        if char == "\\":
            follow = inner[place + 1 : place + 2]
            if follow not in ('"', "\\"):
                return None
            out.append(follow)
            place += 2
            continue
        out.append(char)
        place += 1
    return "".join(out)


def _single_quoted(raw: str) -> str | None:
    if len(raw) < 2 or not raw.endswith("'"):
        return None
    inner = raw[1:-1]
    # Inside single quotes, YAML writes one quote as two.
    if "'" in inner.replace("''", ""):
        return None
    return inner.replace("''", "'")


def _key_problem(values: dict[str, str]) -> str | None:
    for required in ("name", "description"):
        if required not in values:
            return f"the header has no {required}"
    named = name_problem(values["name"])
    if named is not None:
        return named
    if not 1 <= len(values["description"]) <= _LONGEST_DESCRIPTION:
        return "the description is not 1 to 1,024 characters"
    if len(values.get("compatibility", "")) > _LONGEST_COMPATIBILITY:
        return "compatibility is over 500 characters"
    return None
