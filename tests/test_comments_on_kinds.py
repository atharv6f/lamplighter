"""Comments on parts of a sheet and a whiteboard: what a helper reads and changes."""

import json
import time

import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.comment_change import CommentChange
from lamplighter.core.comment_message import MOST_SHOWN, CommentWork, comment_message
from lamplighter.core.sheet import read_sheet
from lamplighter.core.user_message import shown_text, user_message_payload
from lamplighter.ports import (
    ArtifactAt,
    ArtifactComment,
    ArtifactForm,
    ArtifactHead,
    CommentLine,
    MarkedWords,
    TakeOutPart,
    Unreadable,
    WriteCells,
)
from tests.artifact_kit import ARTIFACT, PLAIN, YOU, part_id
from tests.sheet_kit import TODAY
from tests.sqlite.helpers import run

SHEETS: ArtifactForm = SheetForm(IronCalcCalculator(()), lambda: TODAY)
BOARDS: ArtifactForm = WhiteboardForm()
WHEN = "2026-12-01T09:00:00.000Z"


def made(form: ArtifactForm, text: object) -> ArtifactAt:
    """Give the artifact that a text makes, as it is once saved."""
    numbers = iter(range(1, 10_000))
    parts = form.read(json.dumps(text), lambda: part_id(next(numbers)))
    assert not isinstance(parts, Unreadable), parts
    head = ArtifactHead(ARTIFACT, form.type, "Lunch", False, False, 1, "", "", None)
    return with_edits(ArtifactAt(head, 1, PLAIN, ()), parts)


def table(name: str, rows: int, note: str = "") -> dict[str, object]:
    return {
        "name": name,
        "columns": [
            {"name": "Dish", "type": "text", "key": True},
            {"name": "Price", "type": "money", "currency": "$"},
            {"name": "Tip", "type": "money", "formula": "=[Price]*0.1"},
        ],
        "rows": [{"Dish": f"{name} {n}{note}", "Price": n} for n in range(rows)],
    }


def board() -> ArtifactAt:
    return made(
        BOARDS,
        {
            "way": "down",
            "boxes": [
                {"id": "b1", "text": "Buy bread"},
                {"id": "b2", "text": "Set the table"},
                {"id": "b3", "text": "Eat"},
            ],
            "arrows": [{"from": "b1", "to": "b2"}, {"from": "b2", "to": "b3"}],
        },
    )


def message(
    form: ArtifactForm, at: ArtifactAt, part: str | None, marked: str | None = None
) -> str | None:
    """Give what the helper of a comment on a part reads."""
    on = ArtifactComment(
        comment_id="c-000000000001",
        artifact_id=ARTIFACT,
        part_id=part,
        at_version=1,
        marked=None if marked is None else MarkedWords("", marked, ""),
        session_id=None,
        lines=(CommentLine(1, "at", YOU, "waiting", "Is this right?", None),),
    )
    found = comment_message(
        CommentWork(on, at, form.scope(at, part), 1), form, False, WHEN
    )
    return None if found is None else shown_text(user_message_payload(found))


def change(form: ArtifactForm, at: ArtifactAt, part: str, text: str) -> object:
    """Give the edits for what a helper of a comment on a part writes."""
    return run(CommentChange(form, at, form.scope(at, part), part, "m").edits(text))


def taken_out(edits: object) -> set[str]:
    """Give the parts that edits take out, which must do nothing else."""
    assert isinstance(edits, tuple)
    taken = [each for each in edits if isinstance(each, TakeOutPart)]  # pyright: ignore
    assert len(taken) == len(edits)  # pyright: ignore
    return {each.part_id for each in taken}


def part_of(at: ArtifactAt, words: str) -> str:
    """Give the id of the part that has a name or holds these words."""
    return next(
        part.part_id
        for part in at.parts
        if words in (part.name, *part.body.values(), *cells_of(part.body))
    )


def cells_of(body: object) -> tuple[object, ...]:
    held = body.get("cells") if isinstance(body, dict) else None  # pyright: ignore
    return tuple(held.values()) if isinstance(held, dict) else ()  # pyright: ignore


def test_a_comment_on_a_row_shows_the_sheet_the_row_and_the_cell() -> None:
    at = made(SHEETS, table("Soup", 3))
    said = message(SHEETS, at, part_of(at, "Soup 1"), "Price: $1.00")
    assert said is not None
    assert (
        'The comment is on this part of it ("Soup 1"):\n\n'
        '{"Dish": "Soup 1", "Price": 1}'
        '\n\nThey marked these words in it: "Price: $1.00"'
    ) in said
    assert '"formula": "=[Price]*0.1"' in said
    assert "p-0" not in said


def test_a_helper_changes_the_cells_of_its_row_alone() -> None:
    at = made(SHEETS, table("Soup", 3))
    row = part_of(at, "Soup 1")
    price = part_of(at, "Price")
    assert change(SHEETS, at, row, '{"Price": 7}') == (WriteCells(row, 1, {price: 7}),)


@pytest.mark.parametrize("name", ["Price", "Most"])
def test_an_empty_text_takes_a_column_or_a_number_out(name: str) -> None:
    most = {"name": "Most", "type": "money", "formula": "=MAX([Price])"}
    at = made(SHEETS, {**table("Soup", 3), "numbers": [most]})
    assert change(SHEETS, at, part_of(at, name), "") == (
        TakeOutPart(part_of(at, name), 1),
    )


def test_the_last_box_of_a_board_can_go_and_a_group_goes_with_its_boxes() -> None:
    one = {"id": "b1", "text": "Buy bread", "group": "Before"}
    alone = made(BOARDS, {"way": "down", "boxes": [{**one, "group": ""}], "arrows": []})
    box = part_of(alone, "Buy bread")
    assert change(BOARDS, alone, box, "") == (TakeOutPart(box, 1),)
    two = {"id": "b2", "text": "Eat"}
    arrow = {"from": "b1", "to": "b2"}
    grouped = made(BOARDS, {"way": "down", "boxes": [one, two], "arrows": [arrow]})
    group = part_of(grouped, "Before")
    joins = next(part.part_id for part in grouped.parts if part.kind == "arrow")
    gone = taken_out(change(BOARDS, grouped, group, ""))
    assert {group, joins} <= gone <= {group, joins, part_of(grouped, "Buy bread")}


def test_an_empty_text_takes_out_what_the_comment_added_too() -> None:
    at = made(SHEETS, table("Soup", 3))
    first, second = part_of(at, "Soup 0"), part_of(at, "Soup 1")
    # An earlier answer to this comment had made the second row.
    wanted = CommentChange(SHEETS, at, (first, second), first, "m")
    assert run(wanted.edits("")) == (TakeOutPart(first, 1), TakeOutPart(second, 1))


@pytest.mark.parametrize("empty", ["", " \n"])
def test_an_empty_text_takes_one_row_or_one_box_out(empty: str) -> None:
    sheet, drawn = made(SHEETS, table("Soup", 3)), board()
    row, box = part_of(sheet, "Soup 1"), part_of(drawn, "Set the table")
    assert change(SHEETS, sheet, row, empty) == (TakeOutPart(row, 1),)
    # The change of a box may touch all of the board, and still only it goes,
    # with its arrows in the same save, so that one Undo brings them back.
    arrows = [part.part_id for part in drawn.parts if part.kind == "arrow"]
    assert taken_out(change(BOARDS, drawn, box, empty)) == {box, *arrows}
    assert change(BOARDS, drawn, arrows[0], empty) == (TakeOutPart(arrows[0], 1),)
    # A table goes with all that is in it, in one step.
    whole = part_of(sheet, "Soup")
    assert change(SHEETS, sheet, whole, empty) == (TakeOutPart(whole, 1),)


def test_a_board_itself_is_never_taken_out() -> None:
    at = board()
    root = next(part.part_id for part in at.parts if part.kind == "board")
    assert isinstance(change(BOARDS, at, root, ""), Unreadable)


def test_a_row_of_a_very_long_table_is_shown_with_the_rows_near_it() -> None:
    at = made(SHEETS, table("Soup", 3_000))
    began = time.monotonic()
    said = message(SHEETS, at, part_of(at, "Soup 1500"))
    assert time.monotonic() - began < 5
    assert said is not None
    assert "A piece of the sheet" in said
    assert MOST_SHOWN / 2 < len(said) < MOST_SHOWN * 1.2
    for near in (1450, 1499, 1501, 1550):
        assert f'"Soup {near}"' in said
    assert '"Soup 0"' not in said
    assert '"Soup 2999"' not in said
    # Its columns say what the cells are.
    assert '"formula": "=[Price]*0.1"' in said


def test_a_column_of_a_very_long_table_is_shown_with_its_first_rows() -> None:
    at = made(SHEETS, table("Soup", 3_000))
    said = message(SHEETS, at, part_of(at, "Tip"))
    assert said is not None
    assert '"Soup 0"' in said
    assert len(said) < MOST_SHOWN * 1.2


def test_the_tables_beside_a_long_one_are_shown_as_there_is_room() -> None:
    long = "x" * 200
    at = made(
        SHEETS,
        {"tables": [table("Soup", 90, long), table("Cake", 2), table("Tea", 90, long)]},
    )
    said = message(SHEETS, at, part_of(at, "Cake 1"))
    assert said is not None
    # One of the long ones fits beside it, and not both.
    assert '"name": "Cake"' in said
    assert ('"name": "Soup"' in said) != ('"name": "Tea"' in said)


def test_small_tables_before_the_part_are_shown_when_a_long_one_follows() -> None:
    long = table("Soup", 90, "x" * 200)
    small = [table(name, 2) for name in ("Tea", "Pie", "Cake")]
    long_too = table("Stew", 90, "x" * 200)
    at = made(SHEETS, {"tables": [*small, long, long_too]})
    said = message(SHEETS, at, part_of(at, "Soup 1" + "x" * 200))
    assert said is not None
    assert all(f'"name": "{name}"' in said for name in ("Tea", "Pie", "Cake"))
    assert '"name": "Stew"' not in said


def test_a_part_is_named_and_a_whole_table_too_long_is_not_worked_on() -> None:
    at = made(SHEETS, table("Soup", 3_000))
    assert message(SHEETS, at, part_of(at, "Soup")) is None
    assert read_sheet(at.parts)[0].name == "Soup"


def test_a_comment_on_a_box_names_it_and_shows_the_board() -> None:
    at = board()
    said = message(BOARDS, at, part_of(at, "Set the table"))
    assert said is not None
    assert 'on this part of it ("Set the table"):' in said
    arrow = next(part.part_id for part in at.parts if part.kind == "arrow")
    said = message(BOARDS, at, arrow)
    assert said is not None
    assert 'on this part of it ("Buy bread to Set the table"):' in said
