"""A page's result cut to fit the cap: each of its lines bounded, the page in parts.

Every line but the page comes from the page or from what was typed, so
each has a share of the cap and is cut to it. The page is cut into parts
with the room left, less the network line's whole share. A later part is
given with the same lines but the network line, which is held to its
share again, and with no notes, so it fits the cap too.

Sign-in values are hidden before anything is measured, because the
mark that hides one is longer than a short value.
"""

from collections.abc import Iterable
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
# The words around the lines: `Page: `, `Title: `, `Snapshot:`, the parts
# line, `Typed on this page: `, the note that the page is too long, and
# the line ends between them.
_FIXED_CHARS = 300


@dataclass(frozen=True, slots=True)
class PageInput:
    """What one result of a page holds before it is fitted.

    `first` is the result's first line, or "". `notes` are what was done
    about dialogs, tabs and downloads. `typed` is the typed fields' JSON.
    """

    first: str
    address: str
    title: str
    notes: tuple[str, ...]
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
    notes = lines.notes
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


def cut(text: str, most: int) -> str:
    """Give the text, or as much as fits `most` characters with a mark at its end."""
    if len(text) <= most:
        return text
    return text[: most - len(_CUT_MARK)] + _CUT_MARK


def _bounded(cap: int, values: frozenset[str], page: PageInput) -> PageInput:
    # Each line's share: an address an eighth of the cap, a title a
    # twentieth, the notes a fifth together, the typed fields and the
    # network a tenth each. They leave at least a third of the cap less
    # the fixed words for the page.
    def hide(text: str) -> str:
        return replace_values(text, values)

    notes = "\n".join(hide(note) for note in page.notes)
    return PageInput(
        first=cut(hide(page.first), cap // 8),
        address=cut(hide(page.address), cap // 8),
        title=cut(hide(page.title), cap // 20),
        notes=(cut(notes, cap // 5),) if notes else (),
        yaml="",
        typed=cut(hide(page.typed), cap // 10),
        network=cut(hide(page.network), _network_share(cap)),
    )


def _network_share(cap: int) -> int:
    return cap // 10


def _length(lines: PageInput) -> int:
    return sum(
        len(text)
        for text in (lines.first, lines.address, lines.title, *lines.notes, lines.typed)
    )
