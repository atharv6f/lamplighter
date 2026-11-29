"""A page as Playwright's snapshot shows it: its parts, their rows, and its links."""

import json
import re
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlsplit

# The roles of a part that holds a list item or a row of parts, so that
# its first text says which item a press acts on.
ROW_ROLES = frozenset(
    {"row", "listitem", "article", "treeitem", "group", "form", "dialog", "region"}
)
FIELD_ROLES = frozenset({"textbox", "searchbox", "combobox", "spinbutton"})
MOST_WITHIN_CHARS = 200
# A line of the snapshot: `- <role> "<name>" [label]... [ref=<ref>]: <value>`,
# where the name, the labels and the value may each be missing. A role
# that starts with `/` is a property of the line above, such as `/url`.
_LINE = re.compile(
    r'(?P<indent> *)- (?P<role>/?[a-z][a-z-]*)(?: "(?P<name>(?:[^"\\]|\\.)*)")?'
    r"(?P<labels>(?: \[[^\]]*\])*)(?::(?P<value>.*))?"
)
_REF = re.compile(r" \[ref=([A-Za-z0-9]+)\]")
_PAGE_URL = "- Page URL: "
_PAGE_TITLE = "- Page Title: "
_FENCE_START = "```yaml\n"
_FENCE_END = "\n```"
# A YAML value that goes on in the lines below it. The lines it holds are
# the page's text, so none of them is read as a part.
_BLOCK_VALUES = frozenset({"|", "|-", "|+", ">", ">-", ">+"})


@dataclass(frozen=True, slots=True)
class Line:
    """One line of a snapshot: its role, name, ref, value, and the line that holds it.

    `ref` is None for a line that is not a part, such as a `text:` line or
    a link's `/url`. `value` is the text after the line's colon, with
    YAML's quotes taken off, or None when it has none. `holder` is the
    index of the nearest line above with less indent, or None at the top.
    """

    role: str
    name: str
    ref: str | None
    value: str | None
    indent: int
    holder: int | None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """A page as one snapshot showed it: its address, its title, its YAML and lines."""

    address: str
    title: str
    yaml: str
    lines: tuple[Line, ...]

    def part(self, ref: str) -> Line | None:
        """Give the part with this ref, or None when the page holds none."""
        return next((line for line in self.lines if line.ref == ref), None)

    def refs(self) -> frozenset[str]:
        """Give every ref the snapshot holds."""
        return frozenset(line.ref for line in self.lines if line.ref is not None)


def read_snapshot(reply: str) -> Snapshot | None:
    """Give the snapshot in a reply of `browser_snapshot`, or None when it has none."""
    start = reply.find(_FENCE_START)
    if start < 0:
        return None
    end = reply.find(_FENCE_END, start + len(_FENCE_START) - 1)
    if end < 0:
        return None
    yaml = reply[start + len(_FENCE_START) : end]
    return Snapshot(
        address=_page_line(reply, _PAGE_URL),
        title=_page_line(reply, _PAGE_TITLE),
        yaml=yaml,
        lines=read_lines(yaml),
    )


def read_lines(yaml: str) -> tuple[Line, ...]:
    """Give the lines of a snapshot's YAML that a page's parts are read from."""
    lines: list[Line] = []
    block_indent: int | None = None
    for text in yaml.split("\n"):
        indent = len(text) - len(text.lstrip(" "))
        if block_indent is not None and indent > block_indent:
            continue
        block_indent = None
        found = _LINE.fullmatch(text)
        if found is None:
            continue
        value = found["value"]
        if value is not None and value.strip() in _BLOCK_VALUES:
            block_indent = indent
        ref = _REF.findall(found["labels"])
        lines.append(
            Line(
                role=found["role"],
                name=_unquoted(found["name"] or ""),
                ref=ref[-1] if ref else None,
                value=_value(value),
                indent=indent,
                holder=_holder(lines, indent),
            )
        )
    return tuple(lines)


def within(snapshot: Snapshot, ref: str) -> str:
    """Give the first text of the row that holds a part, or "" when there is none.

    The row is the part's nearest holder whose role is a row's. Its first
    text is the name or the value of the first line under it, other than
    the part and the lines the part holds, cut to 200 characters.
    """
    place = _place(snapshot, ref)
    if place is None:
        return ""
    row = _row_of(snapshot.lines, place)
    if row is None:
        return ""
    for index in range(row + 1, len(snapshot.lines)):
        if not _holds(snapshot.lines, row, index):
            break
        if index == place or _holds(snapshot.lines, place, index):
            continue
        line = snapshot.lines[index]
        if line.role.startswith("/"):
            continue
        text = line.name or line.value or ""
        if text:
            return text[:MOST_WITHIN_CHARS]
    return ""


def link_address(snapshot: Snapshot, ref: str) -> str | None:
    """Give the `/url` of a link part, as the snapshot writes it, or None.

    A part that is not a link, or a link with no `/url` line directly
    under it, gives None.
    """
    place = _place(snapshot, ref)
    if place is None or snapshot.lines[place].role != "link":
        return None
    under = place + 1
    if under < len(snapshot.lines):
        line = snapshot.lines[under]
        if line.role == "/url" and line.holder == place:
            return line.value
    return None


def follow_address(page: str, url: str) -> str | None:
    """Give a link's address resolved against its page, or None if it leads nowhere.

    None is given for an address that is not `http://` or `https://`, that
    has a user or a password, or that is the page itself with only another
    `#` part.
    """
    address = urljoin(page, url)
    parts = urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    if "@" in parts.netloc:
        return None
    if urldefrag(address).url == urldefrag(page).url:
        return None
    return address


def _page_line(reply: str, start: str) -> str:
    for line in reply.split("\n"):
        if line.startswith(start):
            return line[len(start) :]
    return ""


def _value(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    return _unquoted(text[1:-1]) if _is_quoted(text) else text


def _is_quoted(text: str) -> bool:
    return len(text) >= 2 and text[0] == '"' and text[-1] == '"'


def _unquoted(text: str) -> str:
    # Playwright writes a quoted name or value with JSON's escapes. One it
    # wrote another way is kept as it is, so nothing is lost or guessed.
    try:
        return str(json.loads(f'"{text}"'))
    except ValueError:
        return text


def _holder(lines: list[Line], indent: int) -> int | None:
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].indent < indent:
            return index
    return None


def _place(snapshot: Snapshot, ref: str) -> int | None:
    return next(
        (index for index, line in enumerate(snapshot.lines) if line.ref == ref), None
    )


def _row_of(lines: tuple[Line, ...], place: int) -> int | None:
    holder = lines[place].holder
    while holder is not None:
        if lines[holder].role in ROW_ROLES:
            return holder
        holder = lines[holder].holder
    return None


def _holds(lines: tuple[Line, ...], outer: int, index: int) -> bool:
    # Whether the line at `outer` holds the line at `index`, at any depth.
    holder = lines[index].holder
    while holder is not None:
        if holder == outer:
            return True
        holder = lines[holder].holder
    return False
