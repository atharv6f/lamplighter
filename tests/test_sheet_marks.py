"""Rows of a sheet that have a color: by a mark's formula, or one of their own."""

import json
from dataclasses import replace
from typing import get_args

import pytest

from lamplighter.core.sheet import NO_MARK, MarkColor, SheetMark
from lamplighter.core.sheet_filter import Showing
from lamplighter.core.sheet_marks import color_on_white, row_colors
from lamplighter.core.sheet_values import work_out_or_typed
from lamplighter.core.sheet_view import table_view
from lamplighter.ports import (
    LAST,
    AddPart,
    ArtifactAt,
    CellError,
    Place,
    ShapePart,
    TakeOutPart,
    WorkedOut,
)
from tests.artifact_kit import part_id
from tests.sheet_kit import TODAY, FailingCalculator, receipts, saved, worked_out
from tests.sheet_texts import (
    FORM,
    RECEIPTS,
    after,
    inserted,
    made,
    problems,
    rewritten,
    row,
    tables,
    the,
)
from tests.sqlite.helpers import run

RED, BLUE = part_id(30), part_id(31)
OVER_50 = {"name": "Large", "color": "red", "formula": "=[Amount]>50"}
LARGE = SheetMark(RED, "Large", "red", saved("=[Amount]>30", in_row=True))
MEALS = SheetMark(BLUE, "Meals", "blue", saved('=[What for]="meals"', in_row=True))


def marked(**more: object) -> ArtifactAt:
    """Give the receipts with a mark for those over 50, and what else is said."""
    return made(json.dumps({**json.loads(RECEIPTS), "marks": [OVER_50], **more}))


def shown(at: ArtifactAt) -> str:
    text = run(FORM.shown(at, None))
    assert isinstance(text, str)
    return text


def faults_of(at: ArtifactAt) -> str:
    faults = run(FORM.faults(at))
    assert isinstance(faults, tuple)
    return "\n".join(faults)


def colors(at: ArtifactAt) -> list[object]:
    """Give the color of each row of the first table, as the app is given it."""
    table = tables(at)[0]
    worked = worked_out(table)
    rows_seen = Showing(tuple(range(len(table.rows))))
    rows = table_view(table, worked, rows_seen, TODAY.year)["rows"]
    assert isinstance(rows, list)
    return [each["mark"] for each in rows if isinstance(each, dict)]


def test_a_row_has_the_color_of_the_last_mark_that_is_true_in_it() -> None:
    table = replace(receipts(), marks=(LARGE, MEALS))
    values = worked_out(table)
    assert values.marks[RED] == (True, False, False, True, False, True, False)
    # The columns that work the marks out are no part of what is shown.
    assert all(len(cells) == 4 for cells in values.rows)
    assert row_colors(table, values.marks) == (
        "blue",
        None,
        None,
        "blue",
        None,
        "red",
        "blue",
    )
    turned = replace(table, marks=(MEALS, LARGE))
    assert row_colors(turned, values.marks)[0] == "red"


def test_a_rows_own_color_lies_over_every_mark() -> None:
    table = replace(receipts(), marks=(LARGE,))
    first, second, *rest = table.rows
    own = (replace(first, mark=NO_MARK), replace(second, mark="green"), *rest)
    table = replace(table, rows=own)
    assert row_colors(table, worked_out(table).marks)[:4] == (
        None,
        "green",
        None,
        "red",
    )


@pytest.mark.parametrize(
    ("answer", "color"),
    [
        (True, "red"),
        (False, None),
        (3, "red"),
        (0, None),
        (None, None),
        ("yes", None),
        (CellError("#REF!"), None),
    ],
)
def test_any_number_but_0_marks_a_row_as_in_excel(
    answer: WorkedOut, color: str | None
) -> None:
    table = replace(receipts(), marks=(LARGE,))
    answers = {RED: (answer,) * len(table.rows)}
    assert row_colors(table, answers)[0] == color


def test_a_sheet_that_is_too_heavy_shows_the_rows_own_colors() -> None:
    table = replace(receipts(), marks=(LARGE,))
    first, *rest = table.rows
    table = replace(table, rows=(replace(first, mark="green"), *rest))
    (values,) = run(work_out_or_typed(FailingCalculator(), [table], TODAY))
    assert row_colors(table, values.marks) == ("green", *[None] * 6)


def test_a_mark_is_made_with_the_sheet_and_read_as_it_was_written() -> None:
    at = marked()
    assert colors(at) == [None, "red", "red"]
    text = FORM.written(at, FORM.scope(at, None))
    assert json.loads(text)["marks"] == [OVER_50]
    assert json.loads(FORM.written(at, (the(at, "Large"),))) == OVER_50
    assert rewritten(at, None, text) == ()
    part = next(each for each in at.parts if each.name == "Large")
    assert (FORM.word(at, part), FORM.label(at, part.part_id)) == ("mark", "Large")


def test_a_model_reads_which_rows_are_marked() -> None:
    at = marked()
    at = after(at, rewritten(at, row(at, 0), {"_mark": "none"}))
    text = shown(at)
    assert f"{the(at, 'Large')} {json.dumps(OVER_50)} true in 2 rows" in text
    lines = {line.partition(" ")[0]: line for line in text.splitlines()}
    assert lines[row(at, 0)].endswith(" never marked")
    assert lines[row(at, 1)].endswith(" marked red")
    results = run(FORM.results(at))
    assert isinstance(results, tuple)
    assert "the mark Large: true in 2 rows" in results


def test_a_row_added_later_is_marked_too() -> None:
    at = marked()
    more = {"rows": [{"Where": "Ferry", "Amount": 80}]}
    at = after(at, inserted(at, Place(the(at, "Receipts"), LAST), more))
    assert colors(at) == [None, "red", "red", "red"]


def test_a_mark_for_today_is_gone_tomorrow() -> None:
    today = {"name": "New", "color": "yellow", "formula": "=[Date]=TODAY()"}
    at = marked(marks=[today])
    more = {"rows": [{"Date": TODAY.isoformat(), "Where": "Ferry"}]}
    at = after(at, inserted(at, Place(the(at, "Receipts"), LAST), more))
    assert colors(at) == [None, None, None, "yellow"]
    more = {"rows": [{"Date": "2026-01-13", "Where": "Tram"}]}
    at = after(at, inserted(at, Place(the(at, "Receipts"), LAST), more))
    assert colors(at) == [None, None, None, "yellow", None]


def test_one_row_gets_its_own_color_and_keeps_it() -> None:
    at = marked()
    edits = rewritten(at, row(at, 0), {"_mark": "yellow"})
    source = {"source": {"kind": "email", "title": "Bill"}}
    assert edits == (ShapePart(row(at, 0), 3, "", {**source, "mark": "yellow"}),)
    at = after(at, edits)
    # A change of a cell says nothing of the color, so it stays.
    at = after(at, rewritten(at, row(at, 0), {"Amount": 31}))
    assert colors(at) == ["yellow", "red", "red"]
    assert json.loads(FORM.written(at, (row(at, 0),)))["_mark"] == "yellow"
    at = after(at, rewritten(at, row(at, 0), {"_mark": None}))
    assert colors(at) == [None, "red", "red"]


def test_a_row_can_be_kept_from_every_mark() -> None:
    at = marked()
    at = after(at, rewritten(at, row(at, 1), {"_mark": "none"}))
    assert colors(at) == [None, None, "red"]
    # Null takes that off as well, and the table's marks hold again.
    at = after(at, rewritten(at, row(at, 1), {"_mark": None}))
    assert colors(at) == [None, "red", "red"]


def test_a_new_row_comes_with_its_color() -> None:
    at = made(RECEIPTS)
    more = [{"Where": "Ferry", "_mark": "Yellow"}, {"Where": "Tram", "_mark": None}]
    edits = inserted(at, Place(the(at, "Receipts"), LAST), {"rows": more})
    assert isinstance(edits, tuple)
    assert [each.settings for each in edits if isinstance(each, AddPart)] == [
        {"mark": "yellow"},
        {},
    ]


def test_a_mark_is_added_changed_and_taken_off() -> None:
    at = made(RECEIPTS)
    table = the(at, "Receipts")
    at = after(at, inserted(at, Place(None, table), OVER_50))
    assert colors(at) == [None, "red", "red"]
    mark = the(at, "Large")
    at = after(at, rewritten(at, mark, {"color": "blue"}))
    assert colors(at) == [None, "blue", "blue"]
    # The same name again is the same mark, and it goes over the others.
    small = {"name": "Small", "formula": "=[Amount]<70"}
    at = after(at, inserted(at, Place(table, LAST), {"marks": [small]}))
    assert colors(at) == ["yellow", "blue", "yellow"]
    at = after(at, inserted(at, Place(table, LAST), {"marks": [OVER_50]}))
    assert [each.name for each in tables(at)[0].marks] == ["Small", "Large"]
    assert the(at, "Large") == mark
    assert colors(at) == ["yellow", "red", "red"]
    assert colors(after(at, (TakeOutPart(mark, 3),))) == ["yellow", None, "yellow"]


def test_no_marks_takes_the_rows_own_colors_off_too() -> None:
    at = marked()
    at = after(at, rewritten(at, row(at, 0), {"_mark": "green"}))
    table = the(at, "Receipts")
    kept = after(at, rewritten(at, table, {"note": "February"}))
    assert colors(kept) == ["green", "red", "red"]
    other = after(at, rewritten(at, table, {"marks": [OVER_50 | {"color": "blue"}]}))
    assert colors(other) == ["green", "blue", "blue"]
    gone = after(at, rewritten(at, table, {"marks": []}))
    assert colors(gone) == [None, None, None]
    # What stands in the same text is new, so it stays.
    rows = [{"Where": "Rail", "_mark": "blue"}, {"Where": "Alma"}]
    whole = {"columns": json.loads(RECEIPTS)["columns"], "rows": rows}
    new = after(at, rewritten(at, table, {"marks": None, **whole}))
    assert colors(new) == ["blue", None]


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"marks": [{"name": "New"}]}, 'write {"_mark": "yellow"} to that row'),
        ({"marks": [{"formula": "=TRUE"}]}, "A mark's name is missing"),
        ({"marks": [OVER_50 | {"color": "pink"}]}, "yellow, orange, red, green, blue"),
        ({"marks": [OVER_50 | {"formula": "=[Price]>1"}]}, "The formula of the mark"),
        ({"marks": [OVER_50 | {"row": 1}]}, "A mark has no `row`"),
        ({"marks": [OVER_50, OVER_50]}, "Two marks are called Large"),
        ({"marks": "yellow"}, "`marks` is written as a list"),
        ({"rows": [{"Where": "a", "_mark": "gold"}]}, "Row 1: `_mark` has no color"),
        (
            {"marks": [OVER_50 | {"name": f"Mark {at}"} for at in range(21)]},
            "at most 20 marks",
        ),
    ],
)
def test_a_mark_that_is_wrong_is_refused(change: dict[str, object], said: str) -> None:
    at = made(RECEIPTS)
    assert said in problems(rewritten(at, the(at, "Receipts"), change))


def test_marks_added_one_by_one_have_the_same_limit() -> None:
    at = marked(marks=[OVER_50 | {"name": f"Mark {at}"} for at in range(20)])
    more = inserted(at, Place(the(at, "Receipts"), LAST), {"marks": [OVER_50]})
    assert "at most 20 marks" in problems(more)
    # One of them again is no mark more.
    again = {"marks": [OVER_50 | {"name": "Mark 3", "color": "blue"}]}
    at = after(at, inserted(at, Place(the(at, "Receipts"), LAST), again))
    assert len(tables(at)[0].marks) == 20


def test_a_mark_without_an_answer_is_told_of_after_the_save() -> None:
    at = marked()
    at = after(at, (TakeOutPart(the(at, "Amount"), 3),))
    faults = faults_of(at)
    assert "the mark Large has no answer in 3 rows. A column is gone." in faults
    text = marked(marks=[OVER_50 | {"formula": "=[Where]"}])
    assert "It comes to a text" in faults_of(text)
    empty = OVER_50 | {"formula": '=IF([Amount]>50,TRUE,"")'}
    assert faults_of(marked(marks=[empty])) == faults_of(made(RECEIPTS))


def test_a_column_a_mark_adds_up_keeps_its_type() -> None:
    amount = {"name": "Amount", "type": "money", "currency": "$"}
    mark = OVER_50 | {"formula": "=SUM([Amount])>9"}
    at = made(json.dumps({"name": "A", "columns": [amount], "marks": [mark]}))
    said = problems(rewritten(at, the(at, "Amount"), {"type": "text"}))
    assert "adds up Amount" in said


def test_each_color_on_white_is_light_enough_to_read_on() -> None:
    assert color_on_white("yellow") == "#ffee99"
    for color in get_args(MarkColor):
        red, green, blue = bytes.fromhex(color_on_white(color)[1:])
        assert 0.2126 * red + 0.7152 * green + 0.0722 * blue > 190


def test_what_the_app_writes_for_rows_alike_is_true_in_them() -> None:
    """The app writes these formulas when a color is chosen for more than one row."""
    sheet = {
        "name": "Trip",
        "columns": [
            "What",
            {"name": "Day", "type": "date"},
            {"name": "P", "type": "tick"},
        ],
        "rows": [
            {"What": 'a")+1&("', "Day": "2026-01-12", "P": True},
            {"What": "A[b]", "Day": "2026-01-11"},
        ],
    }
    for formula, colored in [
        ('=[What]="a"")+1&("""', [True, False]),
        ('=[What]="A[b]"', [False, True]),
        ("=[Day]=TODAY()", [True, False]),
        ("=[Day]=DATE(2026,1,11)", [False, True]),
        ("=[P]", [True, False]),
        ("=NOT([P])", [False, True]),
    ]:
        mark = {"name": "Alike", "formula": formula}
        at = made(json.dumps({**sheet, "marks": [mark]}))
        assert [color is not None for color in colors(at)] == colored, formula
