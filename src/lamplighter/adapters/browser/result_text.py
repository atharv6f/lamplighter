"""The text of one browser result: its lines, the page cut into parts, the network."""

import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import quote

from lamplighter.ports import JsonValue

SIGN_IN_VALUE = "<sign-in value>"
MOST_HOSTS_NAMED = 10
_PERCENT = re.compile(r"%[0-9A-F]{2}")
_WHY = {
    "request": "not a request the guard takes",
    "ip_literal": "an IP address",
    "port": "not the web's port",
    "not_on_list": "not this site's",
    "lookup": "no address found",
    "not_public": "not public",
    "refused_network": "a refused network",
    "connect": "no connection",
    "too_many": "too many at once",
    "cap": "over the cap",
}


@dataclass(frozen=True, slots=True)
class PageLines:
    """The lines a result gives of a page, each left out when it is empty.

    `first` is the line a follow starts with, or an open's note that the
    browser had stopped and was started again. `notes` are what was done
    about the page's dialogs, tabs and downloads. `part` and `parts` say
    which part of the page `snapshot` is, of how many. `typed` is the JSON
    text of the fields typed on the page, as `typed_json` writes it.
    """

    first: str
    address: str
    title: str
    notes: tuple[str, ...]
    snapshot: str
    part: int
    parts: int
    typed: str
    network: str


def result_text(lines: PageLines) -> str:
    """Give a result's lines in their order, each only when it has something."""
    out: list[str] = []
    if lines.first:
        out.append(lines.first)
    if lines.address:
        out.append(f"Page: {lines.address}")
    if lines.title:
        out.append(f"Title: {lines.title}")
    out.extend(lines.notes)
    if lines.snapshot:
        out.append("Snapshot:")
        out.append(lines.snapshot)
    if lines.parts > 1:
        out.append(parts_line(lines.part, lines.parts))
    if lines.typed:
        out.append(f"Typed on this page: {lines.typed}")
    if lines.network:
        out.append(lines.network)
    return "\n".join(out)


def typed_json(typed: Sequence[JsonValue]) -> str:
    """Give the typed fields as the result writes them, or "" when there are none."""
    if not typed:
        return ""
    return json.dumps(list(typed), sort_keys=True, ensure_ascii=False)


def parts_line(part: int, parts: int) -> str:
    """Give the line that says which part of a page a result holds."""
    if part < parts:
        return (
            f"This page has {parts} parts. This is part {part}. Use browser_look"
            f" with part {part + 1} for the next."
        )
    return f"This page has {parts} parts. This is part {part}, the last."


def cut_into_parts(yaml: str, room: int) -> tuple[str, ...]:
    """Cut a page's YAML into parts of at most `room` characters, at line ends.

    A line longer than a part is cut at the part's end. Joined, the parts
    give the YAML back exactly. A page with no text is one empty part.
    """
    if room < 1:
        raise ValueError("a part must have room for one character")
    parts: list[str] = []
    current = ""
    for line in yaml.splitlines(keepends=True):
        if len(current) + len(line) <= room:
            current += line
            continue
        if current:
            parts.append(current)
        while len(line) > room:
            parts.append(line[:room])
            line = line[room:]
        current = line
    if current or not parts:
        parts.append(current)
    return tuple(parts)


def replace_values(text: str, values: Iterable[str]) -> str:
    """Give the text with each sign-in value replaced by `<sign-in value>`.

    Every character that any value covers is hidden, and each run of them
    becomes one `<sign-in value>`. So two values that overlap, or one
    inside another, leave no piece of either shown. Each value is also
    hidden in the forms a page or Playwright writes it in: percent-encoded,
    as in a link's address, and with JSON's escapes, as in a snapshot's
    quoted name. The caller gives only values long enough to hide; the
    spec's floor is 8 characters, where the sign-in is loaded.
    """
    forms = {form for value in values for form in _written_forms(value)}
    if not any(form in text for form in forms):
        # Most results hold no value, and the walk below goes by character.
        return text
    hidden = [False] * len(text)
    for value in forms:
        at = text.find(value)
        while at >= 0:
            hidden[at : at + len(value)] = [True] * len(value)
            at = text.find(value, at + 1)
    out: list[str] = []
    for index, char in enumerate(text):
        if not hidden[index]:
            out.append(char)
        elif index == 0 or not hidden[index - 1]:
            out.append(SIGN_IN_VALUE)
    return "".join(out)


def _written_forms(value: str) -> set[str]:
    if not value:
        return set()
    encoded = quote(value, safe="")
    escaped = json.dumps(value, ensure_ascii=False)[1:-1]
    # Playwright puts a line in single quotes, and doubles each one in it,
    # when the line's name holds `: ` or a brace.
    return {
        value,
        encoded,
        _PERCENT.sub(lambda found: found[0].lower(), encoded),
        escaped,
        escaped.replace("'", "''"),
    }


def network_line(lines: Sequence[Mapping[str, JsonValue]]) -> str:
    """Give the network line from the guard's lines since the last call, or "".

    It counts the connections, then names at most ten hosts of each kind,
    the most used first: the ones let through, the ones refused with the
    first reason, and in fixture mode the ones asked for a page that is
    not there.
    """
    allowed: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    refused: dict[str, str] = {}
    refused_count: Counter[str] = Counter()
    count = 0
    for line in lines:
        event = line.get("event")
        host = str(line.get("host") or "a request with no host")
        if event in ("allowed", "page"):
            allowed[host] += 1
        elif event == "missing":
            missing[host] += 1
        elif event == "refused":
            refused.setdefault(host, _WHY.get(str(line.get("why")), "refused"))
            refused_count[host] += 1
        else:
            continue
        count += 1
    if count == 0:
        return ""
    said = [f"Network since the last call: {count} connections."]
    if allowed:
        said.append(f"Allowed: {_named(allowed, lambda host: str(allowed[host]))}.")
    if refused:
        said.append(f"Refused: {_named(refused_count, lambda host: refused[host])}.")
    if missing:
        said.append(f"Not found: {_named(missing, lambda host: str(missing[host]))}.")
    return " ".join(said)


def _named(counts: Counter[str], why: Callable[[str], str]) -> str:
    ranked = sorted(counts, key=lambda host: (-counts[host], host))
    named = [f"{host} ({why(host)})" for host in ranked[:MOST_HOSTS_NAMED]]
    left = len(ranked) - MOST_HOSTS_NAMED
    if left > 0:
        named.append(f"and {left} more")
    return ", ".join(named)
