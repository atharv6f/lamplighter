"""The promises of the port that works out a sheet's formulas."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.ironcalc_calculator import calculator as calculator_file
from lamplighter.ports import (
    MOST_CELL_CHARS,
    CellError,
    Failure,
    Formula,
    Grid,
    SheetCalculator,
)


@pytest.fixture
def calculator() -> SheetCalculator:
    return IronCalcCalculator(())


def test_formulas_are_worked_out_and_the_rest_comes_back(
    calculator: SheetCalculator,
) -> None:
    grid: Grid = (
        ("rope", 3, 14.5, Formula("=B1*C1")),
        ("charts", 2, 22, Formula("=B2*C2"), True, None),
        (Formula("=SUM(D1:D2)"), Formula('=A1&"!"'), Formula("=B1>B2")),
    )
    assert asyncio.run(calculator.work_out(grid)) == (
        ("rope", 3, 14.5, 43.5),
        ("charts", 2, 22, 44, True, None),
        (87.5, "rope!", True),
    )


def test_a_text_is_never_a_formula(calculator: SheetCalculator) -> None:
    grid: Grid = (("=1+1", "1", "true", Formula("=A1")),)
    found = asyncio.run(calculator.work_out(grid))
    assert found == (("=1+1", "1", "true", "=1+1"),)


@pytest.mark.parametrize(
    ("formula", "code"),
    [
        ("=1/0", "#DIV/0!"),
        ("=C1", "#DIV/0!"),
        ("=D1", "#CIRC!"),
        ("=#REF!*2", "#REF!"),
        ('=1*"a"', "#VALUE!"),
    ],
)
def test_a_formula_without_an_answer_is_an_error_in_its_cell(
    calculator: SheetCalculator, formula: str, code: str
) -> None:
    grid: Grid = ((1, 2, Formula("=A1/0"), Formula(formula)),)
    found = asyncio.run(calculator.work_out(grid))
    assert found == ((1, 2, CellError("#DIV/0!"), CellError(code)),)


def test_an_answer_too_long_for_a_cell_is_an_error(calculator: SheetCalculator) -> None:
    grid: Grid = (("x" * MOST_CELL_CHARS, Formula('=A1&""'), Formula('=A1&"x"')),)
    found = asyncio.run(calculator.work_out(grid))
    assert not isinstance(found, Failure)
    assert found[0][1] == "x" * MOST_CELL_CHARS
    assert found[0][2] == CellError("#VALUE!")


def test_a_day_is_the_number_excel_has(calculator: SheetCalculator) -> None:
    found = asyncio.run(calculator.work_out(((Formula("=DATE(2026,1,1)"),),)))
    assert found == ((46023,),)


def test_a_formula_that_ends_the_calculator_is_refused(
    calculator: SheetCalculator,
) -> None:
    grid: Grid = ((Formula("=" + "(" * 5000 + "1" + ")" * 5000),),)
    found = asyncio.run(calculator.work_out(grid))
    assert isinstance(found, Failure)
    assert (found.kind, found.effect) == ("invalid_input", "none")
    # The next grid is not touched by it.
    assert asyncio.run(calculator.work_out(((Formula("=1+1"),),))) == ((2,),)


def test_a_program_that_ran_out_of_time_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow = tmp_path / "slow.py"
    slow.write_text("import os, signal\nos.kill(os.getpid(), signal.SIGALRM)\n")
    monkeypatch.setattr(calculator_file, "CHILD", slow)
    found = asyncio.run(IronCalcCalculator(()).work_out(((Formula("=1+1"),),)))
    assert isinstance(found, Failure)
    assert (found.kind, "too long" in found.message) == ("too_large", True)


def test_a_grid_larger_than_excels_is_too_large(calculator: SheetCalculator) -> None:
    found = asyncio.run(calculator.work_out(((None,) * 16_385,)))
    assert isinstance(found, Failure) and found.kind == "too_large"


def test_a_grid_with_no_formula_comes_back_as_it_is(
    calculator: SheetCalculator,
) -> None:
    assert asyncio.run(calculator.work_out((("a",), (), (None, 2)))) == (
        ("a",),
        (),
        (None, 2),
    )
