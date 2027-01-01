"""Puts the tables of an artifact side by side, so that a formula can use another's."""

from collections import Counter, deque
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace

from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.core.sheet_formula import (
    BadFormula,
    columns_in,
    plain_name,
    read_saved_formula,
)
from lamplighter.ports import ArtifactAt, ArtifactPart

_BRACKETS = str.maketrans("[]", "()")


def tables_of(at: ArtifactAt) -> tuple[SheetTable, ...]:
    """Give the tables of a sheet. Each knows the others, those of other tabs too."""
    return side_by_side(read_sheet(at.parts), tables_elsewhere(at.others, at.parts))


def side_by_side(
    tables: Sequence[SheetTable], elsewhere: Mapping[str, SheetTable]
) -> tuple[SheetTable, ...]:
    """Let each table use the others, and those that are elsewhere."""
    named = {**elsewhere, **{table.name: table for table in tables}}
    return tuple(
        replace(
            table,
            beside={
                name: each
                for name, each in named.items()
                if each.part_id != table.part_id
            },
        )
        for table in tables
    )


def tables_elsewhere(
    others: Sequence[ArtifactPart], own: Sequence[ArtifactPart]
) -> dict[str, SheetTable]:
    """Give the tables of the other tabs by what a formula calls them.

    One that is alone in its tab goes by the tab's name, since that is what you see.
    `own` are the parts of the tab the formula is in, whose tables come first.
    """
    above = {part.part_id: part for part in others}
    tables = read_sheet(others)
    held = Counter(_tab_of(table, above).part_id for table in tables)
    named: dict[str, SheetTable] = {}
    taken = {plain_name(table.name) for table in read_sheet(own)}
    for table in tables:
        tab = _tab_of(table, above)
        name = tab.name if held[tab.part_id] == 1 else table.name
        if plain_name(name) in taken:
            name = f"{tab.name}: {table.name}"
        # A formula has the name in brackets.
        name = name.translate(_BRACKETS)
        taken.add(plain_name(name))
        named[name] = table
    return named


def _tab_of(table: SheetTable, above: Mapping[str, ArtifactPart]) -> ArtifactPart:
    parent = above[table.part_id].parent
    assert parent is not None
    return above[parent]


def tables_used(table: SheetTable) -> tuple[SheetTable, ...]:
    """Give the other tables a table's formulas use, and those that these use."""
    of_column = {
        column.part_id: each
        for each in table.beside.values()
        for column in each.columns
    }
    found: dict[str, SheetTable] = {}
    left = deque([*_used_in_rows(table), *_used_round_rows(table)])
    while left:
        used = of_column.get(left.popleft())
        if used is not None and used.part_id not in found:
            found[used.part_id] = used
            left.extend(_used_in_rows(used))
    return tuple(found.values())


def _used_in_rows(table: SheetTable) -> Iterator[str]:
    for column in table.columns:
        yield from _used(column.formula, in_row=True)


def _used_round_rows(table: SheetTable) -> Iterator[str]:
    for column in table.columns:
        yield from _used(column.total, in_row=False)
    for number in table.numbers:
        yield from _used(number.formula, in_row=False)
    for mark in table.marks:
        yield from _used(mark.formula, in_row=True)


def _used(formula: str | None, in_row: bool) -> Iterator[str]:
    tree = read_saved_formula(formula, in_row) if formula else None
    if tree is not None and not isinstance(tree, BadFormula):
        yield from (named.column for named in columns_in(tree))
