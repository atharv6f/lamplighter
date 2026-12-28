"""The book of offers a chat would have made, and whether you'd have wanted each.

It is one file in the store's folder, `offers.jsonl`. A row names a reply by
its session and run, and holds no word of a chat, so deleting a chat leaves
nothing of what was said in it here.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import get_args

from lamplighter.adapters.jsonl_book import JsonlBook, RowForm
from lamplighter.core import OfferKind
from lamplighter.ports import from_stored, read_saved_json

OFFERS_FILE = "offers.jsonl"
OFFER_KINDS: tuple[OfferKind, ...] = get_args(OfferKind.__value__)
# The silent try has worked once you marked this many repeats, and wanted three
# in four of them.
MARKED_FIRST = 4
WANTED_SHARE = 0.75
type OfferBook = JsonlBook[LookedAt]


@dataclass(frozen=True, slots=True)
class LookedAt:
    """A reply the model looked at, and your mark when it chose an offer.

    `at` is when the row was made and `day` the day of the chat, as
    `YYYY-MM-DD`. `kind` is None when the model chose nothing. `wanted` is
    None for such a row, and for an offer you could not judge.
    """

    at: str
    session_id: str
    run_id: str
    day: str
    kind: OfferKind | None = None
    wanted: bool | None = None


def offer_book(store: Path) -> OfferBook:
    """Give the book kept in the store's folder. It is made by its first row."""
    return JsonlBook(store / OFFERS_FILE, _FORM)


def mark_lines(rows: Sequence[LookedAt]) -> list[str]:
    """Give one line for each kind that was offered: how many, and how many wanted."""
    lines: list[str] = []
    for kind in OFFER_KINDS:
        mine = [row for row in rows if row.kind == kind]
        wanted = sum(row.wanted is True for row in mine)
        unwanted = sum(row.wanted is False for row in mine)
        if mine:
            lines.append(
                f"{kind}: {len(mine)} offered, {wanted} wanted, {unwanted} not wanted"
            )
    return lines


def silent_try_worked(rows: Sequence[LookedAt]) -> bool:
    """Say whether you wanted enough of the repeats that were only shown to you."""
    judged = _judged_repeats(rows)
    enough = sum(judged) >= len(judged) * WANTED_SHARE
    return len(judged) >= MARKED_FIRST and enough


def shown_yet(rows: Sequence[LookedAt]) -> str:
    """Say whether the chats offer to keep going by themselves, or what is missing."""
    if silent_try_worked(rows):
        return "Your chats now offer to do a weekly request by themselves."
    judged = _judged_repeats(rows)
    return (
        "Your chats offer nothing by themselves until you've marked"
        f" {MARKED_FIRST} repeats and wanted three in four of them. So far:"
        f" {len(judged)} marked, {sum(judged)} wanted."
    )


def _judged_repeats(rows: Sequence[LookedAt]) -> list[bool]:
    marks = (row.wanted for row in rows if row.kind == "repeat")
    return [wanted for wanted in marks if wanted is not None]


def _read(line: str) -> LookedAt:
    return from_stored(LookedAt, read_saved_json(line))


def _text(row: LookedAt) -> str:
    return json.dumps(asdict(row))


def _refused(rows: Sequence[LookedAt], row: LookedAt) -> None:
    return None


_FORM = RowForm[LookedAt](
    read=_read,
    text=_text,
    refused=_refused,
    unreadable=lambda _line: "is not a row of the offers",
    source="offers",
)
