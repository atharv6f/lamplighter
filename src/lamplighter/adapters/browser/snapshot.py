"""A page as Playwright's snapshot shows it: its parts, their rows, and its links."""

import re
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlsplit

from lamplighter.adapters.browser.replies import without_dialog

# The roles of a part that holds a list item or a row of parts, so that
# its first text says which item a press acts on.
ROW_ROLES = frozenset(
    {"row", "listitem", "article", "treeitem", "group", "form", "dialog", "region"}
)
FIELD_ROLES = frozenset({"textbox", "searchbox", "combobox", "spinbutton"})
MOST_WITHIN_CHARS = 200
# A line of the snapshot: `- <key>` or `- <key>: <value>`, where the key
# is `<role> "<name>" [label]...`, and the name and the labels may be
# missing. A role that starts with `/` is a property of the line above,
# such as `/url`. Playwright writes the name with JSON's quotes, and puts
# the whole key in YAML's single quotes when it holds `: `, ` #`, `{`, `}`
# or a backtick. A name it writes as `/<text>/`, with no quotes, is left
# unread, since the page's text in it could pass for a ref.
_LINE = re.compile(r"(?P<indent> *)- (?P<rest>.*)")
_QUOTED_KEY = re.compile(r"'(?P<key>(?:[^']|'')*)'(?P<tail>.*)")
_KEY = re.compile(
    r'(?P<role>/?[a-z][a-z-]*)(?: "(?P<name>(?:[^"\\]|\\.)*)")?'
    r"(?P<labels>(?: \[[^\]]*\])*)"
)
_TAIL = re.compile(r"(?::(?P<value>.*))?")
_REF = re.compile(r" \[ref=([A-Za-z0-9]+)\]")
# The escapes of JSON in a name, and of Playwright's YAML in a value, which
# writes `\xNN` for a control character.
_ESCAPE = re.compile(r"\\(?:x(?P<x>[0-9a-fA-F]{2})|u(?P<u>[0-9a-fA-F]{4})|(?P<c>.))")
_ESCAPED = {
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    '"': '"',
    "\\": "\\",
    "/": "/",
}
_PAGE_URL = "- Page URL: "
_PAGE_TITLE = "- Page Title: "
_FENCE_START = "```yaml\n"
_FENCE_END = "\n```"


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


def read_snapshot(text: str) -> Snapshot | None:
    """Give the snapshot in a reply of `browser_snapshot`, or None when it has none.

    A reply that shows a dialog has none: the dialog holds the page, and
    its text, which the page wrote, could hold a snapshot of its own.
    """
    reply, dialog = without_dialog(text)
    if dialog is not None:
        return None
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
    """Give the lines of a snapshot's YAML that a page's parts are read from.

    A line of another shape is left out, so nothing in it can be read as
    a part. Its lines below are then held by the line above it.
    """
    lines: list[Line] = []
    for text in yaml.split("\n"):
        found = _LINE.fullmatch(text)
        parts = None if found is None else _key_and_value(found["rest"])
        if found is None or parts is None:
            continue
        key, value = parts
        indent = len(found["indent"])
        ref = _REF.findall(key["labels"])
        lines.append(
            Line(
                role=key["role"],
                name=_unescaped(key["name"] or ""),
                ref=ref[-1] if ref else None,
                value=_value(value),
                indent=indent,
                holder=_holder(lines, indent),
            )
        )
    return tuple(lines)


def field_value(snapshot: Snapshot, ref: str) -> str:
    """Give what a field holds, or "" when it holds nothing.

    Playwright writes a field's value after its colon, unless the field
    has a property line such as `/placeholder`: then the value is on the
    `text:` line under it, after the properties.
    """
    place = _place(snapshot, ref)
    if place is None:
        return ""
    value = snapshot.lines[place].value
    if value is not None:
        return value
    for line in snapshot.lines[place + 1 :]:
        if line.holder != place:
            break
        if line.role == "text":
            return line.value or ""
    return ""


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
    try:
        address = urljoin(page, url)
        parts = urlsplit(address)
    except ValueError:
        # The page wrote the address, such as `http://[x`, which no
        # browser could open either.
        return None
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


def _key_and_value(rest: str) -> tuple[re.Match[str], str | None] | None:
    quoted = _QUOTED_KEY.fullmatch(rest)
    if quoted is not None:
        key = _KEY.fullmatch(quoted["key"].replace("''", "'"))
        tail = _TAIL.fullmatch(quoted["tail"])
    else:
        key = _KEY.match(rest)
        tail = None if key is None else _TAIL.fullmatch(rest[key.end() :])
    if key is None or tail is None:
        return None
    return key, tail["value"]


def _value(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    return _unescaped(text[1:-1]) if _is_quoted(text) else text


def _is_quoted(text: str) -> bool:
    return len(text) >= 2 and text[0] == '"' and text[-1] == '"'


def _unescaped(text: str) -> str:
    # An escape this does not know is kept as it was written, so nothing
    # is guessed. Half of a surrogate pair cannot be written out later, so
    # it becomes the replacement character.
    def one(escape: re.Match[str]) -> str:
        code = escape["x"] or escape["u"]
        if code is not None:
            char = chr(int(code, 16))
            return "\ufffd" if 0xD800 <= ord(char) <= 0xDFFF else char
        return _ESCAPED.get(escape["c"], escape[0])

    return _ESCAPE.sub(one, text)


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
