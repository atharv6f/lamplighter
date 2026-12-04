"""A page's result cut to fit the cap: each of its lines bounded, the page in parts.

Every line but the page comes from the page or from what was typed, so
each has a share of the cap and is cut to it. The page is cut into parts
with the room left, less the network line's whole share. A later part is
given with the same lines but the network line, which is held to its
share again, and with no notes, so it fits the cap too.

Sign-in values are hidden before anything is measured, because the
mark that hides one is longer than a short value, and a value cut in
two would no longer be found.

A downloaded file's text is fitted last, into what the notes' share has
left, so it never pushes out a note about a dialog or a tab, and the
line that says it was cut is always kept.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from lamplighter.adapters.browser.result_text import (
    PageLines,
    cut_into_parts,
    replace_values,
    result_text,
)

MOST_KEPT_PARTS = 100
TOO_LONG = (
    f"The page is longer than {MOST_KEPT_PARTS} parts, so its end is left out."
    " Use browser_find to search all of it."
)
_CUT_MARK = "…"
# A download's head holds the page's name for the file, cut to 200, and
# its size; the words that say it was cut fit in the rest. The line that
# counts the downloads left out fits in its own room.
_MOST_HEAD_CHARS = 260
_CUT_WORDS_CHARS = 70
_COUNT_CHARS = 50
# The words around the lines: `Page: `, `Title: `, `Snapshot:`, the parts
# line, `Typed on this page: `, the note that the page is too long, and
# the line ends between them.
_FIXED_CHARS = 300


@dataclass(frozen=True, slots=True)
class DownloadText:
    """A downloaded text file to show: what names it, and its text.

    `head` is `Downloaded "<name>", <n> bytes`, with the page's name for
    the file already escaped.
    """

    head: str
    text: str


type Note = str | DownloadText


@dataclass(frozen=True, slots=True)
class PageInput:
    """What one result of a page holds before it is fitted.

    `first` is the result's first line, or "". `notes` are what was done
    about dialogs, tabs and downloads. `typed` is the typed fields' JSON.
    """

    first: str
    address: str
    title: str
    notes: tuple[Note, ...]
    yaml: str
    typed: str
    network: str


@dataclass(frozen=True, slots=True)
class Fitted:
    """A result's text with the page's first part, and every part kept."""

    text: str
    parts: tuple[str, ...]


def first_result(cap: int, values: Iterable[str], page: PageInput) -> Fitted:
    """Give a page's result within `cap` characters, and the page's parts."""
    hidden = frozenset(values)
    lines = _bounded(cap, hidden, page)
    room = cap - _FIXED_CHARS - _network_share(cap) - _length(lines)
    parts = cut_into_parts(replace_values(page.yaml, hidden), room)
    notes = (lines.notes,) if lines.notes else ()
    if len(parts) > MOST_KEPT_PARTS:
        parts = parts[:MOST_KEPT_PARTS]
        notes = (*notes, TOO_LONG)
    text = result_text(
        PageLines(
            first=lines.first,
            address=lines.address,
            title=lines.title,
            notes=notes,
            snapshot=parts[0],
            part=1,
            parts=len(parts),
            typed=lines.typed,
            network=lines.network,
        )
    )
    return Fitted(text, parts)


def later_result(
    cap: int,
    values: Iterable[str],
    page: PageInput,
    parts: tuple[str, ...],
    part: int,
) -> str:
    """Give a later part of a page as it was last given, within `cap` characters.

    `page` holds the page's address, title and typed fields as they were
    when it was cut, and this call's network line. Its notes and its first
    line are not given.
    """
    lines = _bounded(cap, frozenset(values), page)
    return result_text(
        PageLines(
            first="",
            address=lines.address,
            title=lines.title,
            notes=(),
            snapshot=parts[part - 1],
            part=part,
            parts=len(parts),
            typed=lines.typed,
            network=lines.network,
        )
    )


def fitted_text(cap: int, values: Iterable[str], text: str) -> str:
    """Give any other result's text with sign-in values hidden, cut to the cap."""
    return cut(replace_values(text, values), cap)


def fitted_notes(cap: int, values: Iterable[str], notes: Sequence[Note]) -> str:
    """Give the notes as lines within their share of the cap, values hidden.

    The other notes come first, cut together to the share. Each download
    then gets what is left, its text cut with a line that says how much
    is shown. Downloads that find no room are counted in one last line,
    whose room is kept from the start.
    """
    downloads = [note for note in notes if isinstance(note, DownloadText)]
    share = cap // 5 - (_COUNT_CHARS if downloads else 0)
    plain = "\n".join(
        replace_values(note, values) for note in notes if isinstance(note, str)
    )
    lines = [cut(plain, share)] if plain else []
    room = share - sum(len(line) + 1 for line in lines)
    left_out = 0
    for download in downloads:
        line = _download_line(download, values, room)
        if line is None:
            left_out += 1
            continue
        lines.append(line)
        room -= len(line) + 1
    if left_out:
        lines.append(f"{left_out} more downloaded files were not shown.")
    return "\n".join(lines)


def _download_line(note: DownloadText, values: Iterable[str], room: int) -> str | None:
    # The whole file when it fits, else its start and how much of it, else
    # only its head, else None.
    head = cut(replace_values(note.head, values), _MOST_HEAD_CHARS)
    text = replace_values(note.text, values)
    whole = f"{head}:\n{text}"
    if len(whole) <= room:
        return whole
    shown = room - len(head) - _CUT_WORDS_CHARS
    if shown > 0:
        return (
            f"{head}, so only its first {shown} characters are shown:\n{text[:shown]}"
        )
    only_head = f"{head}. There was no room left to show it."
    return only_head if len(only_head) <= room else None


def cut(text: str, most: int) -> str:
    """Give the text, or as much as fits `most` characters with a mark at its end."""
    if len(text) <= most:
        return text
    return text[: most - len(_CUT_MARK)] + _CUT_MARK


@dataclass(frozen=True, slots=True)
class _Lines:
    # A result's lines, each with values hidden and cut to its share.
    first: str
    address: str
    title: str
    notes: str
    typed: str
    network: str


def _bounded(cap: int, values: frozenset[str], page: PageInput) -> _Lines:
    # Each line's share: an address an eighth of the cap, a title a
    # twentieth, the notes a fifth together, the typed fields and the
    # network a tenth each. They leave at least a third of the cap less
    # the fixed words for the page.
    def hide(text: str) -> str:
        return replace_values(text, values)

    return _Lines(
        first=cut(hide(page.first), cap // 8),
        address=cut(hide(page.address), cap // 8),
        title=cut(hide(page.title), cap // 20),
        notes=fitted_notes(cap, values, page.notes),
        typed=cut(hide(page.typed), cap // 10),
        network=cut(hide(page.network), _network_share(cap)),
    )


def _network_share(cap: int) -> int:
    return cap // 10


def _length(lines: _Lines) -> int:
    return sum(
        len(text)
        for text in (lines.first, lines.address, lines.title, lines.notes, lines.typed)
    )
