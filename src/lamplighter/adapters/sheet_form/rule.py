"""One rule over every row, such as 5% more on every pay, run once."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from lamplighter.adapters.sheet_form.cells import WrongCell, read_cell
from lamplighter.adapters.sheet_form.problems import Problems
from lamplighter.core.sheet import (
    MOST_AMOUNT,
    CellForm,
    SheetColumn,
    SheetRow,
    SheetTable,
)
from lamplighter.core.sheet_formula import (
    BadFormula,
    columns_in,
    read_formula,
    read_saved_formula,
    saved_formula,
)
from lamplighter.core.sheet_shown import decimals_of, error_words
from lamplighter.core.sheet_values import work_out
from lamplighter.ports import (
    CellError,
    Failure,
    JsonObject,
    SheetCalculator,
    Unreadable,
    WorkedOut,
)

# Two columns that are there only while the rule is run.
_SET, _WHERE = "rule-set", "rule-where"


@dataclass(frozen=True, slots=True)
class RowRule:
    """A formula whose answer is written into a column, in the rows `where` is true."""

    table_id: str
    column_id: str
    set: str
    where: str | None

    async def run(
        self, calculator: SheetCalculator, tables: Sequence[SheetTable], today: date
    ) -> SheetTable | Unreadable | Failure:
        """Give the table with the rule's answers in its rows."""
        table = next(each for each in tables if each.part_id == self.table_id)
        column = next(each for each in table.columns if each.part_id == self.column_id)
        extra = (
            SheetColumn(_SET, "", column.form, self.set),
            SheetColumn(_WHERE, "", CellForm("tick"), self.where or "=TRUE"),
        )
        ruled = replace(table, columns=(*table.columns, *extra))
        values = await work_out(calculator, ruled, today)
        if isinstance(values, Failure):
            return values
        rows: list[SheetRow] = []
        for row, cells in zip(table.rows, values.rows, strict=True):
            if self._leaves(row, cells[-1]):
                rows.append(row)
                continue
            try:
                value = read_cell(_answer(cells[-2], column.form), column.form)
            except WrongCell as wrong:
                return Unreadable((f"The rule's answer for {row.part_id} {wrong}",))
            rows.append(replace(row, cells={**row.cells, self.column_id: value}))
        return replace(table, rows=tuple(rows))

    def _leaves(self, row: SheetRow, where: WorkedOut) -> bool:
        """Say whether a row stays as it is.

        An empty cell counts as 0 in a formula. A rule that changes what is
        there would write 0 where nothing was, so it leaves an empty cell.
        """
        if where is not True:
            return True
        tree = read_saved_formula(self.set, in_row=True)
        uses_itself = not isinstance(tree, BadFormula) and any(
            named.column == self.column_id for named in columns_in(tree)
        )
        return uses_itself and row.cells.get(self.column_id) is None


def read_rule(
    table: SheetTable, column_id: str, given: JsonObject, problems: Problems
) -> RowRule | None:
    """Read `set` and `where` of a column's text, when it has them."""
    if "set" not in given:
        if "where" in given:
            problems.add("`where` says which rows a `set` changes, and there is none.")
        return None
    column = next(each for each in table.columns if each.part_id == column_id)
    if column.formula is not None:
        problems.add(f"The column {column.name} is worked out, so change its formula.")
        return None
    formulas = [
        _formula(table, name, given[name], problems)
        for name in ("set", "where")
        if name in given
    ]
    rule = formulas[0]
    if rule is None:
        return None
    where = formulas[1] if len(formulas) > 1 else None
    return RowRule(table.part_id, column_id, rule, where)


def _formula(
    table: SheetTable, name: str, value: object, problems: Problems
) -> str | None:
    if isinstance(value, bool | int | float):
        # The same number or tick for every row is a formula too, the shortest.
        value = f"={value}"
    if not isinstance(value, str):
        problems.add(f"`{name}` is a formula, written as a text.")
        return None
    tree = read_formula(value, table.ids(), True, table.ids_beside())
    if isinstance(tree, BadFormula):
        problems.add(f"The formula of `{name}`, {value[:80]}: {tree.why}")
        return None
    return saved_formula(tree)


def _answer(value: WorkedOut, form: CellForm) -> None | bool | int | float | str:
    if isinstance(value, CellError):
        words = error_words(value)
        raise WrongCell(f"is missing: {words[0].lower()}{words[1:]}.")
    if not isinstance(value, float):
        return value
    # One that is too large is left for `read_cell` to refuse.
    if form.type == "money" and abs(value) <= MOST_AMOUNT:
        # An amount that is kept is one that can be paid, so that the total is
        # the sum of what you see. A half goes up, as `shown` writes it.
        cent = Decimal(1).scaleb(-(decimals_of(form) or 0))
        return float(Decimal(repr(value)).quantize(cent, ROUND_HALF_UP))
    # Working out leaves a tail of digits, such as 32.550000000000004.
    return float(f"{value:.15g}")
