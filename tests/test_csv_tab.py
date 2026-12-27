"""How the texts of a CSV file become numbers, days and codes."""

import pytest

from lamplighter.core import csv_tab as module
from lamplighter.core.csv_tab import csv_tab
from lamplighter.ports import ReadCell


def cells(text: str) -> tuple[ReadCell, ...]:
    found = csv_tab("teas", text)
    assert found is not None
    return found.cells


def column(*texts: str, separator: str = ",") -> list[ReadCell]:
    """Give the cells of a column with these texts, beside one that says nothing."""
    lines = [f'x{separator}"{text}"' for text in ("Head", *texts)]
    return [cell for cell in cells("\n".join(lines)) if cell.column == 2][1:]


def values(*texts: str, separator: str = ",") -> list[object]:
    return [cell.value for cell in column(*texts, separator=separator)]


@pytest.mark.parametrize("separator", [",", ";", "\t", "|"])
def test_the_sign_between_the_cells_is_found(separator: str) -> None:
    text = f"Tea{separator}Cups\nOolong{separator}3\n"
    assert [cell.value for cell in cells(text)] == ["Tea", "Cups", "Oolong", 3]


@pytest.mark.parametrize(
    "text", ["", "A letter to a friend", "Dear Sam,\nthanks.\nSee you.\n", 'a,"b\nc,d']
)
def test_a_text_that_is_no_table_gives_none(text: str) -> None:
    assert csv_tab("letter", text) is None


def test_amounts_have_their_sign_and_decimals_as_a_format() -> None:
    found = column("$1,234.50", "-$3.00")
    assert [(cell.value, cell.format) for cell in found] == [
        (1234.5, '"$"#,##0.00'),
        (-3.0, '"$"#,##0.00'),
    ]
    assert [(cell.value, cell.format) for cell in column("7%", "12.5%")] == [
        (0.07, "0.0%"),
        (0.125, "0.0%"),
    ]


def test_a_comma_before_the_decimals_is_read_by_the_way_the_file_is_written() -> None:
    assert values("1.234,50", "3,1", separator=";") == [1234.5, 3.1]
    # One text fits both ways: a semicolon file is from where the comma is a point.
    assert values("1.234", separator=";") == [1234]
    assert values("1.234") == [1.234]
    assert values("1,234") == [1234]


@pytest.mark.parametrize(
    "texts",
    [
        ("02139", "10115"),
        ("12345678901234567", "1"),
        ("3", "n/a"),
        ("$3", "3 €"),
        ("7%", "0.1"),
    ],
)
def test_a_column_that_is_not_all_amounts_stays_as_it_is_written(
    texts: tuple[str, ...],
) -> None:
    assert values(*texts) == list(texts)


def test_a_day_is_read_once_the_column_says_which_number_is_the_month() -> None:
    assert values("2026-01-02", "2026-12-31") == ["2026-01-02", "2026-12-31"]
    assert values("1/2/2026", "1/13/2026") == ["2026-01-02", "2026-01-13"]
    assert values("1.2.2026", "13.2.2026") == ["2026-02-01", "2026-02-13"]
    assert all(cell.is_day for cell in column("1/13/2026"))
    # In January or in February: nobody can tell.
    assert values("1/2/2026", "3/4/2026") == ["1/2/2026", "3/4/2026"]
    assert values("31/31/2026") == ["31/31/2026"]


def test_more_cells_than_an_excel_file_may_hold_are_no_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "MOST_WORKBOOK_CELLS", 3)
    assert csv_tab("teas", "a,b\nc,d\n") is None


def test_true_and_false_are_ticks() -> None:
    assert values("TRUE", "false") == [True, False]


def test_a_formula_in_a_csv_file_is_a_text() -> None:
    (cell,) = column("=1+1")
    assert (cell.value, cell.formula) == ("=1+1", None)
