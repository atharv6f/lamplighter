"""Reading a formula that names columns, and writing it out again."""

import pytest

from lamplighter.core.sheet_formula import (
    BadFormula,
    read_formula,
    read_saved_formula,
    saved_formula,
    shown_formula,
)

IDS = {"Price": "p-a", "Count": "p-b", "What for": "p-c"}
NAMES = {"p-a": "Price", "p-b": "Pieces", "p-c": "What for"}


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("=[Price]*[Count]", "=[p-a]*[p-b]"),
        (" [price] * [ COUNT ] ", "=[p-a]*[p-b]"),
        ("=-[Price]%^2+(1.5e3-.5)", "=-[p-a]%^2+(1.5e3-.5)"),
        (
            '=sumif([What  for],"a ""b"" [x]",[Price])',
            '=SUMIF([p-c],"a ""b"" [x]",[p-a])',
        ),
        ("=IF([Price]>=2,TRUE,false)", "=IF([p-a]>=2,TRUE,FALSE)"),
        ("=[@Price]/SUM([Price])", "=[@p-a]/SUM([p-a])"),
        ("=MAX(0,[Price]-[Count])", "=MAX(0,[p-a]-[p-b])"),
        ("=TODAY()-[Price]", "=TODAY()-[p-a]"),
    ],
)
def test_a_row_s_formula_is_kept_with_ids(typed: str, kept: str) -> None:
    tree = read_formula(typed, IDS, in_row=True)
    assert not isinstance(tree, BadFormula), tree
    assert saved_formula(tree) == kept
    again = read_saved_formula(kept, in_row=True)
    assert again == tree


def test_a_column_s_new_name_shows_in_its_formulas() -> None:
    tree = read_saved_formula("=[@p-a]*[p-b]+[p-z]", in_row=True)
    assert not isinstance(tree, BadFormula)
    assert shown_formula(tree, NAMES) == "=[@Price]*[Pieces]+[?]"


@pytest.mark.parametrize(
    ("typed", "says"),
    [
        ("=[Prize]*2", "no column [Prize]. The columns are [Price], [Count]"),
        ('=WEBSERVICE("http://x.example/"&[Price])', "WEBSERVICE can't be used"),
        ('=HYPERLINK("http://x.example","a")', "HYPERLINK can't be used"),
        ("=B2*C2", "B2 is no column"),
        ("=Count*Price", "Count is a column, so write it as [Count]."),
        ("=SUM(sales[Price])", "with the column alone in [ ], such as =SUM([Amount])"),
        ("=cmd|'/c calc'!A0", "can't be read"),
        ("=SUM([Price]*[Count])", "SUM takes a whole column there"),
        ("=SUMIF([What for],1)*", "ends too early"),
        ("=SUMIFS([Price],[What for])", "needs at least 3"),
        ('=SUMIFS([Price],[What for],"a",[Count])', "missing its last input"),
        ("=ABS(1,2)", "at most 1"),
        ("=([Price]", "ends too early"),
        ("=[Price] [Count]", "not expected"),
        ("=1,2", ", is not expected"),
        ("=", "ends too early"),
        ("=" + "(" * 40 + "1" + ")" * 40, "levels deep"),
        ("=1" + "+1" * 1000, "at most 2000"),
    ],
)
def test_a_formula_that_can_t_be_used_says_why(typed: str, says: str) -> None:
    found = read_formula(typed, IDS, in_row=True)
    assert isinstance(found, BadFormula) and says in found.why, found


def test_a_long_formula_that_was_taken_is_read_again_once_saved() -> None:
    # With ids for names it is longer than what was typed.
    ids = {"N": "p-0123456789ab"}
    tree = read_formula("=" + "+".join(["[N]"] * 480), ids, in_row=True)
    assert not isinstance(tree, BadFormula), tree
    kept = saved_formula(tree)
    assert len(kept) > 2_000
    assert read_saved_formula(kept, in_row=True) == tree


def test_a_text_in_single_quotes_is_the_same_text() -> None:
    names = {part_id: name for name, part_id in IDS.items()}
    for typed, kept in (
        ("=SUMIF([Price],'>='&1,[Count])", '=SUMIF([Price],">="&1,[Count])'),
        ("='it''s \"so\"'", '="it\'s ""so"""'),
        ('="it\'s"', '="it\'s"'),
    ):
        tree = read_formula(typed, IDS, in_row=True)
        assert not isinstance(tree, BadFormula), tree
        assert shown_formula(tree, names) == kept


def test_a_test_inside_a_sum_is_told_how_some_rows_are_added_up() -> None:
    for typed in ("=SUMPRODUCT(([Price]>1)*[Count])", "=SUM([Price]*2)"):
        found = read_formula(typed, IDS, in_row=False)
        assert isinstance(found, BadFormula) and "use SUMIFS" in found.why
    other = read_formula("=COUNTIF([Price]*2,1)", IDS, in_row=False)
    assert isinstance(other, BadFormula) and "SUMIFS" not in other.why


def test_a_total_uses_columns_whole() -> None:
    whole = read_formula("=SUM([Price],[Count])/COUNT([Price])", IDS, in_row=False)
    assert not isinstance(whole, BadFormula)
    alone = read_formula("=[Price]*2", IDS, in_row=False)
    assert isinstance(alone, BadFormula) and "Outside of a row" in alone.why
    asked = read_formula("=SUM([@Price])", IDS, in_row=False)
    assert isinstance(asked, BadFormula)
