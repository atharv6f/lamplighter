"""What a model writes a sheet as: reading it, showing it, and changing it."""

import json
import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.sheet_form.how_to import HOW_TO
from lamplighter.core.artifact_changes import Edited, Refused, Since, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.sheet import read_sheet
from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    Failure,
    JsonObject,
    JsonValue,
    MovePart,
    Place,
    ShapePart,
    TakeOutPart,
    Unreadable,
    WriteCells,
)
from tests.artifact_kit import open_world, part_id
from tests.sheet_kit import TODAY
from tests.sheet_texts import (
    FORM,
    RECEIPTS,
    after,
    ids_from,
    inserted,
    made,
    problems,
    rewritten,
    row,
    tables,
    the,
)
from tests.sqlite.helpers import run


def cells(at: ArtifactAt) -> list[list[object]]:
    """Give the first table's cells, None where one is empty or worked out."""
    table = tables(at)[0]
    return [
        [each.cells.get(column.part_id) for column in table.columns]
        for each in table.rows
    ]


def test_a_text_becomes_a_table_with_columns_numbers_and_rows() -> None:
    at = made(RECEIPTS)
    (table,) = tables(at)
    amount = the(at, "Amount")
    assert [column.name for column in table.columns] == [
        "Date",
        "Where",
        "Amount",
        "Share",
    ]
    assert table.columns[2].total == f"=SUM([{amount}])"
    assert table.columns[3].formula == f"=[{amount}]/SUM([{amount}])"
    assert table.numbers[0].formula == f"=MAX([{amount}])"
    assert cells(at)[1] == ["2026-01-09", "City Taxi", 1022.5, None]
    source = table.rows[0].source
    assert source is not None and (source.kind, source.title) == ("email", "Bill")


def test_the_example_in_the_words_is_a_sheet_with_no_faults() -> None:
    example = FORM.how_to.partition("\n\n")[2].partition("\n\nFor more")[0]
    at = made(example)
    assert run(FORM.faults(at)) == ()
    assert len(tables(at)[0].rows) == 2


def test_what_is_written_can_be_read_again_and_makes_no_edits() -> None:
    at = made(RECEIPTS)
    text = FORM.written(at, FORM.scope(at, None))
    assert "p-" not in text
    assert made(text).parts == at.parts
    assert rewritten(at, None, text) == ()
    for part in at.parts:
        scope = FORM.scope(at, part.part_id)
        assert rewritten(at, part.part_id, FORM.written(at, scope)) == ()


def test_two_tables_are_written_and_read_again() -> None:
    one = json.loads(RECEIPTS)
    two = {"name": "Notes", "columns": ["Note"], "rows": [{"Note": "Pay on Friday"}]}
    at = made(json.dumps({"tables": [one, two]}))
    assert made(FORM.written(at, FORM.scope(at, None))).parts == at.parts
    edits = rewritten(at, None, {"tables": [{"name": "Notes"}, {"name": "Receipts"}]})
    assert isinstance(edits, tuple)
    assert [type(edit) for edit in edits] == [MovePart]
    assert [table.name for table in tables(after(at, edits))] == ["Notes", "Receipts"]


def test_a_block_of_code_round_the_text_is_taken_off() -> None:
    assert made(f"```json{RECEIPTS}```").parts == made(RECEIPTS).parts


def test_a_model_sees_ids_cells_and_what_formulas_come_to() -> None:
    at = made(RECEIPTS)
    text = run(FORM.shown(at, None))
    assert isinstance(text, str)
    assert f"{the(at, 'Amount')} " in text and "comes to $1,116.50" in text
    assert "comes to $1,022.50" in text
    first = f'{row(at, 0)} ["2026-01-11", "Alma", 30, "3%"] from {{"email": "Bill"}}'
    assert first in text
    assert "Rows 1 to 3 of 3" in text


def test_a_long_table_is_shown_in_pieces_and_never_cut_by_a_rewrite() -> None:
    many = {"name": "Long", "columns": ["N"], "rows": [{"N": n} for n in range(250)]}
    at = made(json.dumps(many))
    text = run(FORM.shown(at, None))
    assert isinstance(text, str)
    assert "Rows 1 to 100 of 250" in text
    assert f"Read the part {row(at, 100)}" in text
    more = run(FORM.shown(at, row(at, 100)))
    assert isinstance(more, str)
    assert "Rows 101 to 200 of 250" in more and f"{row(at, 100)} [100]" in more
    few = {**many, "rows": [{"N": n} for n in range(100)]}
    assert "leaves out 150" in problems(rewritten(at, None, few))
    renamed = after(at, rewritten(at, None, {"name": "Longer"}))
    assert tables(renamed)[0].name == "Longer" and len(cells(renamed)) == 250


def test_a_row_takes_the_cells_that_are_written_and_keeps_the_rest() -> None:
    at = made(RECEIPTS)
    edits = rewritten(at, row(at, 0), {"amount": 31})
    assert edits == (WriteCells(row(at, 0), 3, {the(at, "Amount"): 31}),)
    emptied = after(at, rewritten(at, row(at, 0), {"Date": None}))
    assert cells(emptied)[0] == [None, "Alma", 30, None]


def test_a_cell_s_scope_is_its_row() -> None:
    at = made(RECEIPTS)
    cell = f"{row(at, 1)}.{the(at, 'Amount')}"
    assert FORM.scope(at, cell) == (row(at, 1),)
    assert FORM.label(at, cell) == "Amount of City Taxi"
    assert FORM.label(at, the(at, "Share")) == "Share"
    assert FORM.scope(at, "p-ffffffffffff") == ()
    assert FORM.label(at, "p-ffffffffffff") == ""


def test_a_row_is_found_again_by_its_key() -> None:
    at = made(RECEIPTS)
    text = json.loads(RECEIPTS)
    text["rows"] = [
        {"Where": "Post office", "Amount": 9.2},
        {"Where": "rail", "Amount": 70},
        {"Where": "Alma", "Amount": 30},
    ]
    now = after(at, rewritten(at, None, text))
    assert [each.part_id for each in tables(now)[0].rows] == [
        part_id(500),
        row(at, 2),
        row(at, 0),
    ]
    assert cells(now)[1] == ["2025-12-30", "rail", 70, None]


def test_rows_with_no_key_keep_their_ids_where_nothing_changed() -> None:
    columns = ["Task", "Who"]
    first = [{"Task": "Bake", "Who": "Ada"}, {"Task": "Cook"}, {"Task": "Wash"}]
    at = made(json.dumps({"name": "To do", "columns": columns, "rows": first}))
    rows = [{"Task": "Shop"}, {"Task": "Cook"}, {"Task": "Wash"}, {"Task": "Rest"}]
    now = after(at, rewritten(at, None, {"rows": rows}))
    ids = [each.part_id for each in tables(now)[0].rows]
    assert ids == [row(at, 0), row(at, 1), row(at, 2), part_id(500)]
    # The first row is another task now, so it doesn't keep who did the old one.
    assert cells(now)[0] == ["Shop", None]


def test_a_new_name_of_a_column_holds_in_every_formula() -> None:
    at = made(RECEIPTS)
    amount = the(at, "Amount")
    text = {"name": "Cost", "type": "money", "total": "=AVERAGE([Cost])"}
    edits = rewritten(at, amount, text)
    assert isinstance(edits, tuple) and len(edits) == 1
    assert isinstance(edits[0], ShapePart)
    now = after(at, edits)
    assert "=[Cost]/SUM([Cost])" in FORM.written(now, FORM.scope(now, None))
    assert cells(now) == cells(at)


def test_a_column_of_a_new_type_takes_the_cells_that_fit() -> None:
    text = {"name": "T", "columns": ["Cost"], "rows": [{"Cost": "$12"}, {"Cost": "?"}]}
    at = made(json.dumps(text))
    now = after(at, rewritten(at, the(at, "Cost"), {"name": "Cost", "type": "number"}))
    assert cells(now) == [[12], ["?"]]
    found = run(FORM.faults(now))
    assert found == (
        f"{row(at, 1)}: its cell in Cost is no number. Write it as 1234.5.",
    )


def test_what_a_change_of_a_column_or_number_leaves_out_stays() -> None:
    at = made(RECEIPTS)
    before = read_sheet(at.parts)[0]
    now = after(at, rewritten(at, the(at, "Amount"), {"name": "Cost"}))
    now = after(now, rewritten(now, the(now, "Most"), {"name": "Dearest"}))
    now = after(now, rewritten(now, the(now, "Share"), {"decimals": 1}))
    table = read_sheet(now.parts)[0]
    amount, share = before.columns[2:]
    assert table.columns[2] == replace(amount, name="Cost")
    assert table.columns[3] == replace(share, form=replace(share.form, decimals=1))
    assert table.numbers == (replace(before.numbers[0], name="Dearest"),)
    assert cells(now) == cells(at)
    results = run(FORM.results(now))
    assert results == ("Dearest: $1,022.50", "the total of Cost: $1,116.50")
    bare = after(now, rewritten(now, the(now, "Cost"), {"total": None}))
    assert run(FORM.results(bare)) == ("Dearest: $1,022.50",)


@pytest.mark.parametrize("kind", ["text", "choice"])
def test_a_column_that_is_added_up_never_becomes_one_of_texts(kind: str) -> None:
    at = made(RECEIPTS)
    change = {"type": kind, "choices": ["a"]}
    said = problems(rewritten(at, the(at, "Amount"), change))
    assert "adds up Amount, so its type stays number" in said


def test_a_whole_table_written_anew_makes_its_cells_fit_too() -> None:
    text = {"name": "T", "columns": ["Cost"], "rows": [{"Cost": "$12"}]}
    at = made(json.dumps(text))
    again = {"name": "T", "columns": [{"name": "Cost", "type": "number"}]}
    assert cells(after(at, rewritten(at, None, again))) == [[12]]


def test_a_currency_that_was_saved_damaged_stays_out_of_every_format() -> None:
    at = made(RECEIPTS)
    parts = tuple(
        replace(part, settings={**part.settings, "currency": '"x'}) for part in at.parts
    )
    (table,) = read_sheet(parts)
    assert {column.form.currency for column in table.columns} == {""}


def test_the_results_are_the_numbers_and_the_totals_as_you_read_them() -> None:
    at = made(RECEIPTS)
    assert run(FORM.results(at)) == (
        "Most: $1,022.50",
        "the total of Amount: $1,116.50",
    )
    two = {"tables": [json.loads(RECEIPTS), {**json.loads(RECEIPTS), "name": "B"}]}
    found = run(FORM.results(made(json.dumps(two))))
    assert isinstance(found, tuple) and found[2] == "B, Most: $1,022.50"


def test_one_rule_changes_every_row_it_is_for() -> None:
    at = made(RECEIPTS)
    amount = the(at, "Amount")
    now = after(at, rewritten(at, amount, {"set": "=[Amount]*2"}))
    assert [each[2] for each in cells(now)] == [60, 2045, 128]
    some = {"set": "=ROUND([Amount]*1.05,2)", "where": "=[Date]<DATE(2026,1,10)"}
    now = after(at, rewritten(at, amount, some))
    assert [each[2] for each in cells(now)] == [30, 1073.63, 67.2]
    days = after(at, rewritten(at, the(at, "Date"), {"set": "=[Date]+1"}))
    assert cells(days)[2][0] == "2025-12-31"


@pytest.mark.parametrize("value", [0.45, 7, -3, 1e-05])
def test_one_plain_number_can_be_set_in_every_row(value: float) -> None:
    columns = [{"name": "Rate", "type": "number"}]
    rows = [{"Rate": 1}, {"Rate": None}]
    at = made(json.dumps({"name": "Trips", "columns": columns, "rows": rows}))
    now = after(at, rewritten(at, the(at, "Rate"), {"set": value}))
    assert cells(now) == [[value], [value]]


def test_a_rule_writes_money_that_can_be_paid() -> None:
    at = made(RECEIPTS)
    at = after(at, rewritten(at, row(at, 0), {"Amount": 46.5}))
    now = after(at, rewritten(at, the(at, "Amount"), {"set": "=[Amount]*1.05"}))
    assert [each[2] for each in cells(now)] == [48.83, 1073.63, 67.2]


def test_a_refused_change_to_a_column_names_the_one_for_every_row() -> None:
    at = made(RECEIPTS)
    amount = the(at, "Amount")
    wrong = problems(rewritten(at, amount, {"values": [1, 2, 3]}))
    assert "A column has no `values`." in wrong
    assert ", set, " in wrong and ", where." in wrong
    assert "`set` takes a formula that changes every row." in wrong
    # A new column has no rows to change yet.
    columns = [{"name": "Rate", "values": [1]}]
    assert "`set`" not in problems(
        FORM.read(json.dumps({"name": "T", "columns": columns}), ids_from(1))
    )


def test_a_rule_leaves_an_empty_cell_empty_and_a_wrong_answer_out() -> None:
    at = made(RECEIPTS)
    amount = the(at, "Amount")
    at = after(at, rewritten(at, row(at, 0), {"Amount": None}))
    now = after(at, rewritten(at, amount, {"set": "=[Amount]+1"}))
    assert [each[2] for each in cells(now)] == [None, 1023.5, 65]
    wrong = problems(rewritten(at, amount, {"set": "=1/0"}))
    assert row(at, 0) in wrong and "divides by zero" in wrong
    huge = problems(rewritten(at, amount, {"set": "=10^300"}))
    assert "too large a number" in huge
    share = problems(rewritten(at, the(at, "Share"), {"set": "=1"}))
    assert "change its formula" in share
    assert "there is none" in problems(rewritten(at, amount, {"where": "=TRUE"}))


def test_rows_are_added_and_one_with_a_key_that_is_there_is_written_over() -> None:
    at = made(RECEIPTS)
    table = the(at, "Receipts")
    text = {"rows": [{"Where": "Alma", "Amount": 5}, {"Where": "Café", "Amount": 3}]}
    now = after(at, inserted(at, Place(table, row(at, 0)), text))
    assert [each[1:3] for each in cells(now)] == [
        ["Alma", 5],
        ["Café", 3],
        ["City Taxi", 1022.5],
        ["Rail", 64],
    ]
    assert inserted(now, Place(table, LAST), text) == ()
    alone = after(at, inserted(at, Place(table, LAST), {"Where": "Bar"}))
    assert cells(alone)[3][1] == "Bar"


def test_columns_and_numbers_are_added_to_a_table() -> None:
    at = made(RECEIPTS)
    table, amount = the(at, "Receipts"), the(at, "Amount")
    text = {
        "columns": [
            {"name": "Tax", "type": "number", "formula": "=[Amount]*0.2"},
            {"name": "Paid", "type": "tick"},
        ],
        "numbers": [{"name": "Paid", "formula": "=COUNTIF([Paid],TRUE)"}],
        "rows": [{"Where": "Rail", "Paid": True}],
    }
    now = after(at, inserted(at, Place(table, amount), text))
    (changed,) = tables(now)
    assert [column.name for column in changed.columns] == [
        "Date",
        "Where",
        "Amount",
        "Tax",
        "Paid",
        "Share",
    ]
    assert [number.name for number in changed.numbers] == ["Paid", "Most"]
    assert cells(now)[2][4] is True
    assert run(FORM.faults(now)) == ()


def test_a_table_is_added_beside_another() -> None:
    at = made(RECEIPTS)
    text = {"name": "Notes", "columns": ["Note"]}
    now = after(at, inserted(at, Place(None, the(at, "Receipts")), text))
    assert [table.name for table in tables(now)] == ["Receipts", "Notes"]
    assert "Only a table" in problems(inserted(at, Place(row(at, 0), LAST), {"a": 1}))


def test_what_a_table_leaves_out_of_its_lists_is_taken_out() -> None:
    at = made(RECEIPTS)
    text = json.loads(RECEIPTS)
    text["numbers"] = []
    del text["columns"][3], text["rows"][1]
    edits = rewritten(at, None, text)
    assert isinstance(edits, tuple)
    assert set(edits) == {
        TakeOutPart(the(at, "Share"), 3),
        TakeOutPart(the(at, "Most"), 3),
        TakeOutPart(row(at, 1), 3),
    }


def test_sorting_moves_as_few_rows_as_it_can() -> None:
    at = made(RECEIPTS)
    text = json.loads(RECEIPTS)
    text["rows"] = [*text["rows"][1:], text["rows"][0]]
    edits = rewritten(at, None, text)
    assert edits == (MovePart(row(at, 0), 3, the(at, "Receipts"), row(at, 2)),)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"columns": []}, "needs `columns`"),
        ({"columns": "Date"}, "`columns` is written as a list"),
        ({"columns": ["A", "a"]}, "Two columns are called a"),
        ({"columns": ["A[1]"]}, "can't have [ or ]"),
        ({"columns": [{"name": "A", "type": "sum"}]}, "no type of text"),
        ({"columns": [{"name": "A", "width": 3}]}, "no `width`"),
        ({"columns": [{"name": "A", "type": "choice"}]}, "needs `choices`"),
        (
            {"columns": [{"name": "A", "type": "money", "currency": '"$'}]},
            "`currency` is a sign",
        ),
        ({"columns": [{"name": "A", "type": "number", "decimals": 99}]}, "0 to 10"),
        (
            {"columns": [{"name": "A", "formula": "=[B]"}]},
            "The formula of the col",
        ),
        ({"columns": [{"name": "A", "formula": "=B2"}]}, "goes in [ ]"),
        ({"numbers": [{"name": "All"}]}, "needs a `formula`"),
        ({"rows": [{"Price": 3}]}, "there is no such column"),
        ({"rows": [{"Amount": "about 3"}]}, "Row 1: about 3 in Amount is no number"),
        ({"rows": [{"Amount": "12%"}]}, "is a percent"),
        ({"rows": [{"Amount": True}]}, "is no number"),
        ({"rows": [{"Amount": 1e300}]}, "too large"),
        ({"rows": [{"Date": "11 January"}]}, "is no day"),
        ({"rows": [{"Where": "=1+1"}]}, "is a formula"),
        ({"rows": [{"Where": ["a"]}]}, "holds one value"),
        ({"rows": [{"Where": "x", "_from": {"fax": "a"}}]}, "is one of email"),
        ({"rows": ["Alma"]}, "A row is written as an object"),
        ({"name": ""}, "name is missing"),
        ({"colour": "red"}, "A table has no `colour`"),
    ],
)
def test_what_is_wrong_is_said_in_words(change: dict[str, object], said: str) -> None:
    text = json.dumps({**json.loads(RECEIPTS), **change})
    assert said in problems(FORM.read(text, ids_from(1)))


@pytest.mark.parametrize(
    "formula",
    [
        "=SUM([Sold])",
        "=SUM(Stalls[Amount])",
        "=SUM('Stalls'!D2:D9)",
        '=SUMIF([Where],"Alma",Stalls!D2:D9)',
    ],
)
def test_a_formula_for_another_table_is_told_where_its_sum_goes(formula: str) -> None:
    change = {"numbers": [{"name": "All", "formula": formula}]}
    text = json.dumps({**json.loads(RECEIPTS), **change})
    said = problems(FORM.read(text, ids_from(1)))
    assert "Put a sum of a table's rows in that table's own `numbers`" in said


@pytest.mark.parametrize("text", ["", "[]", "{", '{"a": NaN}', "[" * 100_000, "null"])
def test_a_text_that_is_no_sheet_is_never_an_exception(text: str) -> None:
    assert isinstance(FORM.read(text, ids_from(1)), Unreadable)
    at = made(RECEIPTS)
    assert isinstance(rewritten(at, row(at, 0), text), Unreadable)


@pytest.mark.parametrize(
    "change", [{"chart": {"type": "bar"}}, {"rows": [{"Chart": "bar"}]}]
)
def test_a_model_that_puts_a_chart_in_a_sheet_is_told_of_a_page(
    change: dict[str, object],
) -> None:
    text = json.dumps({**json.loads(RECEIPTS), **change})
    assert "make a page that reads this sheet" in problems(FORM.read(text, ids_from(1)))


def test_only_the_first_problems_are_told() -> None:
    text = {**json.loads(RECEIPTS), "rows": [{"Amount": "?"}] * 40}
    found = FORM.read(json.dumps(text), ids_from(1))
    assert isinstance(found, Unreadable)
    assert len(found.problems) == 14 and found.problems[12].startswith("28 more")


@pytest.mark.parametrize(
    ("kind", "written", "kept"),
    [
        ("percent", "15%", 0.15),
        ("percent", 0.07, 0.07),
        ("percent", "7%", 0.07),
        ("number", "-1,234.50", -1234.5),
        ("number", "−3", -3),
        ("money", "€ 12", 12),
        ("money", "-$4.20", -4.2),
        ("money", "12 kr", 12),
        ("tick", "yes", True),
        ("tick", False, False),
        ("date", "2026-01-11T09:30", "2026-01-11"),
        ("text", 47, "47"),
        ("text", True, "Yes"),
        ("choice", "meals", "Meals"),
        ("number", "", None),
    ],
)
def test_a_cell_is_kept_in_the_form_of_its_column(
    kind: str, written: object, kept: object
) -> None:
    column = {"name": "A", "type": kind}
    if kind == "choice":
        column = {"name": "A", "type": kind, "choices": ["Meals", "Travel"]}
    at = made(
        json.dumps({"name": "T", "columns": [column, "B"], "rows": [{"A": written}]})
    )
    assert cells(at) == [[kept, None]]


def test_faults_name_the_part_and_say_what_is_wrong() -> None:
    text = json.loads(RECEIPTS)
    text["rows"] = [{"Where": "Alma"}, {"Where": "alma"}]
    text["numbers"] = [{"name": "Rate", "formula": "=1/SUM([Amount])"}]
    text["columns"][2]["total"] = "=AVERAGE([Amount])"
    at = made(json.dumps(text))
    assert run(FORM.faults(at)) == (
        f"{the(at, 'Amount')}: the total of Amount has no answer. Divides by zero.",
        f"{the(at, 'Share')}: the formula of Share has no answer in 2 rows. "
        f"Divides by zero. The first is {row(at, 0)}.",
        f"{the(at, 'Rate')}: the number Rate has no answer. Divides by zero.",
        f"{the(at, 'Receipts')}: 2 rows have the same key, alma. A key finds one row.",
    )


def test_a_calculator_that_can_t_run_is_a_failure() -> None:
    form = SheetForm(IronCalcCalculator(("/no/such/wall",)), lambda: TODAY)
    at = made(RECEIPTS)
    assert isinstance(run(form.faults(at)), Failure)
    # It is read all the same, or no chat could mend a sheet that is too heavy.
    said = run(form.shown(at, None))
    assert isinstance(said, str)
    assert "Its formulas couldn't be worked out now. The formula program" in said
    assert '"City Taxi", 1022.5, "Not worked out"' in said
    scope = form.scope(at, the(at, "Amount"))
    rule = '{"set": "=1"}'
    assert isinstance(run(form.rewrite(at, scope, rule, ids_from(500))), Failure)


def test_every_added_part_goes_after_one_that_is_there() -> None:
    parts = FORM.read(RECEIPTS, ids_from(1))
    assert isinstance(parts, tuple)
    there = {None, LAST}
    for part in parts:
        assert isinstance(part, AddPart)
        assert part.parent in there and part.after in there
        there.add(part.part_id)


def test_the_store_takes_a_sheet_and_every_kind_of_change(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    parts = FORM.read(RECEIPTS, ids_from(1))
    assert isinstance(parts, tuple)
    world.make(*parts)
    text = json.loads(RECEIPTS)
    del text["columns"][3]
    text["columns"].insert(0, {"name": "Paid", "type": "tick"})
    text["rows"] = [
        {"Where": "Rail", "Paid": True},
        {"Where": "Bar", "Amount": 3, "_from": {"web": "Menu"}},
        {"Where": "Alma", "Date": None},
    ]
    at = world.now()
    edits = rewritten(at, None, text)
    assert isinstance(edits, tuple)
    world.saved(*edits)
    now = world.now()
    assert cells(now) == [
        [True, "2025-12-30", "Rail", 64],
        [None, None, "Bar", 3],
        [None, None, "Alma", 30],
    ]
    assert [part.part_id for part in now.parts] == [
        part.part_id for part in with_edits(at, edits).parts
    ]


def test_a_bare_list_of_cells_goes_by_the_order_of_the_columns() -> None:
    at = made(RECEIPTS)
    written: list[JsonValue] = ["2026-01-08", "City Taxi", 24]
    assert cells(after(at, rewritten(at, row(at, 1), written)))[1][:3] == written
    # With a place for the column that is worked out, which is left aside.
    assert rewritten(at, row(at, 1), [*written, 0.5]) == rewritten(
        at, row(at, 1), written
    )
    assert "The row has 2 cells, and the table has 4 columns" in problems(
        rewritten(at, row(at, 1), ["City Taxi", 24])
    )


def test_a_column_of_numbers_with_no_type_is_one_of_numbers() -> None:
    at = made(
        """{"name": "Runs", "columns": ["Day", "Km", {"name": "Code"}, "Empty"],
        "rows": [["Monday", 5, "7", null], {"Day": "Tuesday", "Km": 6.5, "Code": 8}]}"""
    )
    types = [column.form.type for column in tables(at)[0].columns]
    assert types == ["text", "number", "text", "text"]


@pytest.mark.parametrize(
    "formula",
    [
        "=SUM([Amount])",
        "=1+AVERAGE([Amount])",
        '=SUMIF([Where],"Alma",[Amount])',
        '=SUMIF([Amount],">2")',
        '=SUMIFS([Amount],[Where],"Alma")',
        "=SUMPRODUCT([Tip],[Amount])",
    ],
)
def test_a_sum_of_a_column_of_texts_is_refused(formula: str) -> None:
    # Excel gives 0 for it, and nobody would be told.
    sheet = {
        "name": "Bills",
        "columns": [
            {"name": "Where", "type": "text"},
            {"name": "Tip", "type": "number"},
            {"name": "Amount", "type": "text"},
        ],
        "numbers": [{"name": "All", "formula": formula}],
    }
    said = FORM.read(json.dumps(sheet), ids_from(1))
    assert "adds up Amount, whose type is text" in problems(said)
    sheet["numbers"] = [{"name": "All", "formula": '=COUNTIF([Amount],"4")'}]
    assert isinstance(FORM.read(json.dumps(sheet), ids_from(1)), tuple)


def test_what_is_wrong_in_a_new_sheet_comes_with_how_to_write_one() -> None:
    said = FORM.read("| Item | Cost |", ids_from(1))
    assert isinstance(said, Unreadable)
    assert said.problems[0].startswith("The text is not JSON.")
    assert said.problems[-1] == FORM.how_to


def test_one_thing_alone_is_added_as_what_it_is() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    number = {"name": "Least", "type": "money", "formula": "=MIN([Amount])"}
    column = {"name": "Double", "type": "money", "formula": "=[Amount]*2"}
    plain = {"name": "Paid", "type": "tick"}
    for thing, among in ((number, "numbers"), (column, "columns"), (plain, "columns")):
        now = after(at, inserted(at, Place(table, LAST), thing))
        names = [each.name for each in getattr(tables(now)[0], among)]
        assert names[-1] == thing["name"]
        assert len(tables(now)[0].rows) == 3
    # A row says the table's own columns.
    now = after(at, inserted(at, Place(table, LAST), {"Where": "Bar", "Amount": 4}))
    assert len(tables(now)[0].rows) == 4


def test_a_number_goes_where_it_is_put() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    more = {"numbers": [{"name": "Least", "formula": "=MIN([Amount])"}]}
    for place, order in ((FIRST, ["Least", "Most"]), (the(at, "Most"), None)):
        now = after(at, inserted(at, Place(table, place), more))
        names = [number.name for number in tables(now)[0].numbers]
        assert names == (order or ["Most", "Least"])


def test_a_row_that_says_it_is_new_is_added_beside_one_with_its_key() -> None:
    # You type a row's first cell in the app. It may be the key of another row.
    text = {"name": "Sales", "columns": [{"name": "Item", "key": True}, "Count"]}
    at = made(json.dumps({**text, "rows": [["Mugs", 4]]}))
    table = Place(tables(at)[0].part_id, LAST)
    same = after(at, inserted(at, table, {"rows": [{"Item": "Mugs", "Count": 9}]}))
    assert [row[1] for row in cells(same)] == [9]
    more = after(at, inserted(at, table, {"rows": [{"Item": "Mugs", "_new": True}]}))
    assert [row[0] for row in cells(more)] == ["Mugs", "Mugs"]


@pytest.mark.parametrize("beside", ["Amount", "Most"])
def test_a_row_put_after_a_column_or_a_number_goes_last(beside: str) -> None:
    at = made(RECEIPTS)
    place = Place(tables(at)[0].part_id, the(at, beside))
    now = after(at, inserted(at, place, {"rows": [["", "Bar", 4]]}))
    assert [line[1] for line in cells(now)] == ["Alma", "City Taxi", "Rail", "Bar"]


def test_what_is_no_table_and_goes_beside_one_goes_into_it() -> None:
    # A change names a part to put things after, and none to put them in.
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    for place, order in (
        (table, [0, 1, 2, 3]),
        (LAST, [0, 1, 2, 3]),
        (FIRST, [3, 0, 1, 2]),
    ):
        now = after(at, inserted(at, Place(None, place), {"rows": [["", "Bar", 4]]}))
        assert len(tables(now)) == 1
        places = ["Alma", "City Taxi", "Rail", "Bar"]
        assert [line[1] for line in cells(now)] == [places[each] for each in order]
    second = {"name": "Plan", "columns": ["Shop"]}
    assert len(tables(after(at, inserted(at, Place(None, table), second)))) == 2


def test_a_chat_adds_to_a_table_by_the_shared_changes() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    changes: list[JsonObject] = [
        {"do": "add", "after": table, "text": '{"rows": [["2026-01-12", "Bar", 4]]}'},
        {
            "do": "add",
            "before": the(at, "Most"),
            "text": """{"numbers": [
            {"name": "All", "formula": "=SUM([Amount])"}]}""",
        },
        {"do": "remove", "part": row(at, 0)},
        {"do": "write", "part": row(at, 1), "text": '{"Amount": 5}'},
    ]
    done = run(edits_for({"sheet": FORM}, at, since(at, at), changes, ids_from(500)))
    assert isinstance(done, Edited), done
    assert [line[1:3] for line in cells(done.at)] == [
        ["City Taxi", 5],
        ["Rail", 64],
        ["Bar", 4],
    ]
    assert [number.name for number in tables(done.at)[0].numbers] == ["All", "Most"]


def test_a_replace_with_only_a_part_and_its_new_text_writes_it() -> None:
    at = made(RECEIPTS)
    changes: list[JsonObject] = [
        {"do": "replace", "part": row(at, 1), "text": '{"Amount": 5}'}
    ]
    done = run(edits_for({"sheet": FORM}, at, since(at, at), changes, ids_from(500)))
    assert isinstance(done, Edited), done
    assert cells(done.at)[1][1:3] == ["City Taxi", 5]


FILTER = '{"filter": [{"column": "Amount", "from": 40}]}'


def changed(at: ArtifactAt, change: JsonObject) -> ArtifactAt | None:
    """Give the sheet after one change of a model, or None when it is refused."""
    done = run(edits_for({"sheet": FORM}, at, since(at, at), [change], ids_from(500)))
    return done.at if isinstance(done, Edited) else None


@pytest.mark.parametrize(
    ("do", "place", "words"),
    [
        ("replace", "part", "text"),
        ("replace", "part", "new"),
        ("write", "part", "new"),
        ("add", "after", "text"),
        ("add", "part", "text"),
        ("add", "after", "new"),
    ],
)
def test_a_filter_is_taken_however_a_model_gives_it(
    do: str, place: str, words: str
) -> None:
    at = made(RECEIPTS)
    table = tables(at)[0]
    now = changed(at, {"do": do, place: table.part_id, words: FILTER})
    assert now is not None
    (kept,) = tables(now)[0].filters
    assert (kept.column, kept.low) == (table.ids()["Amount"], 40)
    assert cells(now) == cells(at)


def test_a_filter_copied_as_it_was_read_is_found() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    both = FILTER[:-1] + ', "sort": {"column": "Amount"}}'
    looked_at = changed(at, {"do": "write", "part": table, "text": both})
    assert looked_at is not None
    shown = run(FORM.shown(looked_at, None))
    assert isinstance(shown, str)
    line = next(each for each in shown.splitlines() if "looked at" in each)
    for old in (line.partition(": ")[2], FILTER):
        asked_of: JsonObject = {"do": "replace", "part": table, "old": old}
        now = changed(looked_at, {**asked_of, "new": '{"filter": []}'})
        assert now is not None
        assert tables(now)[0].filters == () and cells(now) == cells(at)
    # With the last column's id, a model is told where the words are.
    assert table in line
    other: JsonObject = {"do": "replace", "part": the(at, "Share"), "old": FILTER}
    asked: list[JsonObject] = [{**other, "new": '{"filter": []}'}]
    none = since(looked_at, looked_at)
    done = run(edits_for({"sheet": FORM}, looked_at, none, asked, ids_from(500)))
    assert isinstance(done, Refused) and f"They are in {table}" in done.why


def test_a_replace_with_a_table_s_rows_is_still_told_of_write() -> None:
    at = made(RECEIPTS)
    some = '{"filter": [], "rows": [{"Where": "Bar"}]}'
    asked: JsonObject = {"do": "replace", "part": tables(at)[0].part_id}
    assert changed(at, {**asked, "text": some}) is None
    assert changed(at, {**asked, "new": some}) is None
    assert changed(at, {**asked, "new": "Costs"}) is None
    assert changed(at, {**asked, "text": FILTER, "new": "filter"}) is None


def colored(text: str) -> ArtifactAt:
    """Give the receipts with a rule for a color, and one row with its own."""
    at = made(RECEIPTS)
    rule = '{"marks": [{"name": "Large", "color": "red", "formula": "=[Amount]>50"}]}'
    now = changed(at, {"do": "add", "after": tables(at)[0].part_id, "text": rule})
    assert now is not None
    now = changed(now, {"do": "write", "part": row(now, 0), "text": text})
    assert now is not None and tables(now)[0].rows[0].mark == "green"
    return now


def test_colors_are_taken_off_by_an_add_as_by_a_write() -> None:
    at = colored('{"_mark": "green"}')
    table = tables(at)[0]
    none = changed(at, {"do": "add", "part": table.part_id, "text": '{"marks": []}'})
    assert none is not None
    assert tables(none)[0].marks == () and tables(none)[0].rows[0].mark is None
    text = '{"_mark": null}'
    one = changed(at, {"do": "add", "part": row(at, 0), "text": text})
    assert one is not None
    assert tables(one)[0].marks == table.marks and tables(one)[0].rows[0].mark is None
    assert cells(one) == cells(none) == cells(at)


@pytest.mark.parametrize("text", ['{"_mark": null}', '{"rows": [{"_mark": "red"}]}'])
def test_a_color_for_no_row_makes_no_empty_row(text: str) -> None:
    at = made(RECEIPTS)
    asked: list[JsonObject] = [
        {"do": "add", "after": tables(at)[0].part_id, "text": text}
    ]
    done = run(edits_for({"sheet": FORM}, at, since(at, at), asked, ids_from(500)))
    assert isinstance(done, Refused) and "to the id of that row" in done.why


def test_some_rows_without_the_columns_take_no_other_rows_out() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    one = '{"rows": [{"Where": "Rail", "Amount": 950}]}'
    for part in ({"part": table}, {}):
        asked: list[JsonObject] = [{"do": "write", **part, "text": one}]
        done = run(edits_for({"sheet": FORM}, at, since(at, at), asked, ids_from(500)))
        assert isinstance(done, Refused)
        assert "leaves out 2 of the rows" in done.why
    columns = json.dumps(json.loads(RECEIPTS)["columns"])
    alone = f'{{"columns": {columns}, {one[1:]}'
    now = changed(at, {"do": "write", "part": table, "text": alone})
    assert now is not None and [line[1] for line in cells(now)] == ["Rail"]


def test_a_field_written_twice_is_refused() -> None:
    at = colored('{"_mark": "green"}')
    asked: list[JsonObject] = [
        {
            "do": "replace",
            "part": tables(at)[0].part_id,
            "old": '{"name": "Receipts"',
            "new": '{"marks": [], "name": "Receipts"',
        }
    ]
    done = run(edits_for({"sheet": FORM}, at, since(at, at), asked, ids_from(500)))
    assert isinstance(done, Refused) and 'has "marks" twice' in done.why


def test_a_filter_is_not_added_over_one_somebody_else_set() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0].part_id
    asked: JsonObject = {"do": "add", "after": table, "text": FILTER}
    others = Since(at, frozenset({table}))
    done = run(edits_for({"sheet": FORM}, at, others, [asked], ids_from(500)))
    assert isinstance(done, Refused) and "Somebody changed this" in done.why
    more: JsonObject = {**asked, "text": '{"rows": [{"Where": "Bar", "Amount": 4}]}'}
    done = run(edits_for({"sheet": FORM}, at, others, [more], ids_from(500)))
    assert isinstance(done, Edited)


def test_a_few_new_words_for_a_column_are_told_of_the_old_ones() -> None:
    at = made(RECEIPTS)
    words: list[JsonObject] = [
        {"do": "replace", "part": the(at, "Share"), "new": "Part"}
    ]
    done = run(edits_for({"sheet": FORM}, at, since(at, at), words, ids_from(500)))
    assert isinstance(done, Refused) and "replace needs old" in done.why


def test_a_row_of_a_table_with_a_column_named_filter_is_a_row() -> None:
    at = made('{"name": "Coffee", "columns": [{"name": "Filter"}], "rows": []}')
    table = tables(at)[0].part_id
    now = changed(at, {"do": "add", "after": table, "text": '{"filter": "V60"}'})
    assert now is not None and len(tables(now)[0].rows) == 1


def replaced(at: ArtifactAt, part: str, old: str, new: str) -> Edited | Refused:
    changes: list[JsonObject] = [
        {"do": "replace", "part": part, "old": old, "new": new}
    ]
    done = run(edits_for({"sheet": FORM}, at, since(at, at), changes, ids_from(500)))
    assert not isinstance(done, Failure), done
    return done


def test_a_replace_of_a_column_s_name_reaches_its_own_total() -> None:
    at = made(RECEIPTS)
    amount = next(c for c in tables(at)[0].columns if c.name == "Amount")
    done = replaced(at, amount.part_id, "Amount", "Cost")
    assert isinstance(done, Edited), done
    (now,) = tables(done.at)
    after = next(c for c in now.columns if c.part_id == amount.part_id)
    assert (after.name, after.total, after.form) == ("Cost", amount.total, amount.form)


def test_a_replace_of_words_a_column_says_twice_outside_its_formulas_asks() -> None:
    choices = '{"name": "Kind", "type": "choice", "choices": ["Kind", "Other"]}'
    at = made(f'{{"name": "T", "columns": [{choices}], "rows": [{{"Kind": "Kind"}}]}}')
    done = replaced(at, tables(at)[0].columns[0].part_id, "Kind", "Sort")
    assert isinstance(done, Refused) and "2 times" in done.why


def test_what_stands_beside_the_tables_is_not_dropped_without_a_word() -> None:
    text = {"tables": [json.loads(RECEIPTS)], "numbers": [{"name": "All"}]}
    said = problems(FORM.read(json.dumps(text), ids_from(1)))
    assert "`numbers` can't stand beside `tables`" in said


def test_a_number_that_uses_another_is_told_how_to_do_without() -> None:
    text = json.loads(RECEIPTS)
    text["numbers"].append({"name": "Tax", "formula": "=[Most]*0.2"})
    said = problems(FORM.read(json.dumps(text), ids_from(1)))
    assert "The number Tax can't use the number Most." in said
    assert "no column" not in said and "needs a `formula`" not in said


def test_the_sum_for_this_week_and_month_that_a_model_is_told_is_right() -> None:
    sunday = date(2026, 12, 27)
    told = re.findall(r'"(=SUMIFS.*?[^\\])"', HOW_TO)
    week, month = (each.replace('\\"', '"') for each in told if "TODAY" in each)
    days = [date(2026, 11, 20) + timedelta(days=n) for n in range(60)]
    rows = [{"Date": day.isoformat(), "Amount": 1} for day in days if day <= sunday]
    columns = [{"name": "Date", "type": "date"}, {"name": "Amount", "type": "number"}]
    numbers = [{"name": "Week", "formula": week}, {"name": "Month", "formula": month}]
    at = made(
        json.dumps(
            {"name": "Log", "columns": columns, "numbers": numbers, "rows": rows}
        )
    )
    said = run(SheetForm(IronCalcCalculator(()), lambda: sunday).shown(at, None))
    assert isinstance(said, str)
    ends = [
        line.split("comes to ")[1] for line in said.splitlines() if "SUMIFS" in line
    ]
    # The week began on Monday the 21st, and the month on the 1st.
    assert ends == ["7", "27"]


def test_quotes_that_end_a_formula_too_early_are_named() -> None:
    open_quotes = '{"numbers": [{"name": "Food", "formula": "=SUMIF([A],"Food",[B])"}]}'
    found = FORM.read(open_quotes, ids_from(1))
    assert not isinstance(found, tuple) and "A quote inside a formula" in str(found)
    # Another slip in a text whose formulas are fine isn't laid to them.
    other = FORM.read('{"rows": [{"A": 1},,], "total": "=SUM([A])"}', ids_from(1))
    assert "not JSON" in str(other) and "A quote inside" not in str(other)
