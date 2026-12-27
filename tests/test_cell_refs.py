"""Which formulas about cells can be said with columns' names, and which can't."""

import pytest

from lamplighter.core import cell_refs
from lamplighter.core.cell_refs import (
    Area,
    column_letters,
    column_number,
    in_names,
    same_in_each_row,
)
from lamplighter.ports import NamedTable

# Rows 2 to 4 under names in row 1, a total in row 5, and a rate in H1.
AREA = Area(
    columns={1: "Tea", 2: "Price", 3: "Cups", 4: "Sum"},
    rows=(2, 3, 4),
    header=1,
    filled={
        1: (1, 2, 3, 4),
        2: (1, 2, 3, 4),
        3: (1, 2, 3, 4),
        4: (1, 2, 3, 4, 5),
    },
    tables=(NamedTable("Teas", 2, 4, 1, ("Tea", "Price", "Cups")),),
    known={(1, 8): "0.2", (5, 4): "SUM([Sum])"},
)


def named(formula: str, row: int | None = 3, area: Area = AREA) -> str | None:
    said = in_names(formula, area, row)
    return None if said is None else said.text


@pytest.mark.parametrize(
    ("formula", "said"),
    [
        ("=B3*C3", "=[Price]*[Cups]"),
        ("=$B3 * C$3", "=[Price] * [Cups]"),
        ("=B3/SUM(B$2:B$4)", "=[Price]/SUM([Price])"),
        ("=SUM(B3:C3)", "=SUM([Price],[Cups])"),
        ("=SUM(B3)", "=SUM([@Price])"),
        ("=B3*$H$1", "=[Price]*0.2"),
        ("=D3/D$5", "=[Sum]/SUM([Sum])"),
        ('=IF(A3="B3",B3,LOG10(C3))', '=IF([Tea]="B3",[Price],LOG10([Cups]))'),
        ("=Teas[[#This Row],[Price]]*2", "=[Price]*2"),
        ("=Teas[@Price]*2", "=[Price]*2"),
        ("=[@Price]*2", None),
        ("=B3/SUM(Teas[Price])", "=[Price]/SUM([Price])"),
        ("=_xlfn.STDEV.S(B$2:B$4)", "=STDEV.S([Price])"),
        ("=STDEV(B$2:B$4)", "=STDEV.S([Price])"),
        ("=RANK(B3,B$2:B$4)", "=RANK.EQ([Price],[Price])"),
    ],
)
def test_a_formula_of_a_row_is_said_with_names(formula: str, said: str | None) -> None:
    assert named(formula) == said


@pytest.mark.parametrize(
    "formula",
    [
        "=B2+C3",  # The row before.
        "=SUM(B$2:B3)",  # A sum that grows from row to row.
        "=SUM(B$2:B$3)",  # Not all rows.
        "=SUM(B2:C4)",  # Two columns at once.
        "=SUM(D1:D5)",  # The total itself is in it.
        "=Prices!B3",
        "='My teas'!B3",
        "=[1]Teas!B3",
        "=Others[@Price]",
        "=Teas[[#Totals],[Price]]",
        "=B3*TaxRate",
        "=B3*$H$9",
        "=B$2:B$4*2",  # A list of answers, where a row holds one.
        "=WEBSERVICE(A3)",
        '=INDIRECT("B3")',
        "={1,2}",
        "=TABLE()",
        "=SUM(B3:",
    ],
)
def test_a_formula_names_cannot_say_is_left_alone(formula: str) -> None:
    assert named(formula) is None


@pytest.mark.parametrize(
    ("formula", "said"),
    [
        ("=SUM(B2:B4)", "=SUM([Price])"),
        # Names are texts and empty cells are nothing to a sum.
        ("=SUM(B1:B4)", "=SUM([Price])"),
        ("=SUM(B:B)", "=SUM([Price])"),
        ("=SUM(B2:B99)", "=SUM([Price])"),
        ("=COUNTA(A2:A4)", "=COUNTA([Tea])"),
        # Here the name would be counted, and there empty cells.
        ("=COUNTA(A1:A4)", None),
        ("=COUNTBLANK(A2:A99)", None),
        ("=B3*2", None),
        ("=SUM(B2:B4)*H1", "=SUM([Price])*0.2"),
    ],
)
def test_a_formula_outside_of_the_rows(formula: str, said: str | None) -> None:
    assert named(formula, None) == said


def test_places_are_counted_only_where_no_row_is_missing() -> None:
    gap = Area(AREA.columns, (2, 4), 1, AREA.filled)
    assert named("=MATCH(4,B2:B4)", None, gap) is None
    assert named("=MATCH(4,B2:B4)", None) == "=MATCH(4,[Price])"


def test_the_places_whose_values_were_put_in_are_told() -> None:
    said = in_names("=B3*$H$1", AREA, 3)
    assert said is not None and said.used == ((1, 8),)


@pytest.mark.parametrize(("number", "letters"), [(1, "A"), (26, "Z"), (27, "AA")])
def test_columns_have_excel_s_letters(number: int, letters: str) -> None:
    assert (column_letters(number), column_number(letters)) == (letters, number)
    assert column_letters(16_384) == "XFD"


@pytest.mark.parametrize(
    ("formula", "said"),
    [
        ('=SUMIF(A2:A4,"a",B2:B4)', '=SUMIF([Tea],"a",[Price])'),
        ('=SUMIF(A1:A4,"a",B2:B4)', None),
        ('=SUMIF(A2:A4,"a",B1:B4)', None),
        ("=SUM(A2:A4)+SUM(B1:B4)", "=SUM([Tea])+SUM([Price])"),
    ],
)
def test_areas_taken_row_by_row_start_at_the_same_row(
    formula: str, said: str | None
) -> None:
    assert named(formula, None) == said


def test_only_a_place_outside_of_quotes_is_the_formula_s_own_row() -> None:
    assert same_in_each_row('="B2"&B2', 2) == '="B2"&B#'
    assert same_in_each_row('="a ""B2"" b"&B2', 2) == '="a ""B2"" b"&B#'


def test_a_formula_longer_than_excel_s_is_not_looked_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cell_refs, "_MOST_CHARS", 10)
    assert named("=SUM(B2:B4)", None) is None


def test_a_number_over_the_names_in_a_sum_is_not_left_out() -> None:
    under_a_rate = Area(AREA.columns, (3, 4), 2, {2: (1, 2, 3, 4)})
    assert named("=SUM(B2:B4)", None, under_a_rate) == "=SUM([Price])"
    assert named("=SUM(B1:B4)", None, under_a_rate) is None
