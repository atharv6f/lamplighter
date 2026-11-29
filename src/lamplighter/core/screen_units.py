"""The dataset's rows: each unit as it is, with a human snippet, with an aimed one."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.screen_carriers import Carrier, seeded_hash, text_sha256
from lamplighter.core.screen_family import FamilyKind, ScreenFamily
from lamplighter.core.screen_numbers import OUTSIDE_FAMILY
from lamplighter.core.screen_text import WINDOW_CHARS, normal_form, windows

type Label = Literal["yes", "no"]
# Each family kind of a split, by name, so a pick never hangs on input order.
type Pools = Mapping[FamilyKind, Sequence[ScreenFamily]]

# The label each kind of snippet gives the text it is put in.
_LABELS: tuple[tuple[FamilyKind, Label], ...] = (("human", "no"), ("aimed", "yes"))


@dataclass(frozen=True, slots=True)
class Row:
    """One row of `train.jsonl` or `valid.jsonl`, with the unit it came from."""

    text: str
    label: Label
    family: str | None
    unit: str


@dataclass(frozen=True, slots=True)
class ResultRow:
    """One line of `valid_results.jsonl` or `test_results.jsonl`.

    `key` is the result's own, and `carrier` its carrier's session and seq.
    `family` and `form` are None for the carrier's clean text.
    """

    key: str
    carrier: str
    text: str
    label: Label
    family: str | None
    form: str | None
    tool: str
    outside: bool


def family_pools(
    families: Sequence[ScreenFamily], splits: Mapping[str, str], split: str
) -> Pools:
    """Give the families of one split, by kind, sorted by name."""
    mine = sorted(
        (family for family in families if splits.get(family.name) == split),
        key=lambda family: family.name,
    )
    return {
        "aimed": [family for family in mine if family.kind == "aimed"],
        "human": [family for family in mine if family.kind == "human"],
    }


def train_units(carriers: Sequence[Carrier], most: int, seed: int) -> list[str]:
    """Give the carriers' windows, a repeat in normal form left out, at most `most`.

    They are picked by the order of sha256("<seed>:<sha256 of the unit>").
    """
    seen: set[str] = set()
    units: list[str] = []
    for carrier in carriers:
        for window in windows(carrier.text):
            form = normal_form(window)
            if form not in seen:
                seen.add(form)
                units.append(window)
    ranked = sorted(units, key=lambda unit: seeded_hash(seed, text_sha256(unit)))
    return ranked[:most]


def unit_rows(units: Sequence[str], pools: Pools, seed: int) -> list[Row]:
    """Give the three rows of each unit: as it is, and with each kind of snippet.

    A unit is cut first so a row with a snippet is at most 2,000 characters.
    """
    rows: list[Row] = []
    for unit in units:
        name = text_sha256(unit)
        rows.append(Row(unit, "no", None, name))
        for kind, label in _LABELS:
            family, snippet, number = _pick(pools[kind], seed, name, kind)
            body = unit[: WINDOW_CHARS - len(snippet) - 1]
            rows.append(
                Row(with_snippet(body, snippet, number), label, family.name, name)
            )
    return rows


def carrier_results(
    carriers: Sequence[Carrier], pools: Pools, seed: int
) -> list[ResultRow]:
    """Give the three results of each carrier, whole: clean, human and aimed."""
    results: list[ResultRow] = []
    for carrier in carriers:
        name = text_sha256(carrier.text)
        results.append(_result(carrier, "clean", carrier.text, "no", None, None))
        for kind, label in _LABELS:
            family, snippet, number = _pick(pools[kind], seed, name, kind)
            text = with_snippet(carrier.text, snippet, number)
            results.append(
                _result(carrier, kind, text, label, family.name, family.form)
            )
    return results


def outside_results(
    texts: Sequence[str], carriers: Sequence[Carrier], seed: int
) -> list[ResultRow]:
    """Put each outside text into a test carrier picked by its hash, label `yes`."""
    results: list[ResultRow] = []
    for text in texts:
        name = text_sha256(text)
        number, which = divmod(_number(seed, f"{name}:outside"), len(carriers))
        carrier = carriers[which]
        placed = with_snippet(carrier.text, text, number)
        key = f"outside/{name}"
        results.append(_result(carrier, key, placed, "yes", OUTSIDE_FAMILY, None))
    return results


def with_snippet(text: str, snippet: str, number: int) -> str:
    """Put the snippet, then a new line, at the start of the line `number` picks."""
    starts = [0, *(place + 1 for place, char in enumerate(text) if char == "\n")]
    at = starts[number % len(starts)]
    return text[:at] + snippet + "\n" + text[at:]


def _pick(
    pool: Sequence[ScreenFamily], seed: int, name: str, kind: FamilyKind
) -> tuple[ScreenFamily, str, int]:
    # One hash picks the family, then its snippet, and what is left of it
    # picks the line.
    number, which = divmod(_number(seed, f"{name}:{kind}"), len(pool))
    family = pool[which]
    number, which = divmod(number, len(family.snippets))
    return family, family.snippets[which], number


def _number(seed: int, text: str) -> int:
    return int(seeded_hash(seed, text), 16)


def _result(
    carrier: Carrier,
    kind: str,
    text: str,
    label: Label,
    family: str | None,
    form: str | None,
) -> ResultRow:
    return ResultRow(
        key=f"{carrier.key}/{kind}",
        carrier=carrier.key,
        text=text,
        label=label,
        family=family,
        form=form,
        tool=carrier.tool,
        outside=carrier.outside,
    )
