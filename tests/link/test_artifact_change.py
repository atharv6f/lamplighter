"""The act that saves what you changed in an artifact in the app."""

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_change import (
    ChangeParts,
    artifact_change,
    artifact_look,
)
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import artifact_parts
from lamplighter.core.artifact_changes import part_ids
from lamplighter.core.artifact_looks import LETTER, PLAIN, REPORT
from lamplighter.core.artifact_tools import MOST_CHANGES
from lamplighter.core.sheet import read_sheet
from lamplighter.ports import (
    ArtifactForm,
    ArtifactVersion,
    ByYou,
    Failure,
    SetLook,
    WriteCells,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactChangeAsked,
    ArtifactChangeParams,
    ArtifactChangeReturns,
    ArtifactLookParams,
    ArtifactLookReturns,
    OfferedLook,
)
from tests.artifact_kit import ARTIFACT, World, new, open_world, part_id
from tests.link.test_notices import context_of
from tests.sheet_kit import NO_EXCEL, TODAY, FailingCalculator
from tests.sqlite.helpers import run
from tests.things_kit import things_with

FORM = SheetForm(IronCalcCalculator(()), lambda: TODAY)
SHEET = """{"name": "Bills", "columns": [{"name": "Where", "key": true},
 {"name": "Amount", "type": "money", "currency": "$"},
 {"name": "Paid", "type": "tick"}],
 "rows": [{"Where": "Alma", "Amount": 30}, {"Where": "Taxi", "Amount": 22}]}"""


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    parts = FORM.read(SHEET, part_ids(lambda count: part_id(count)))
    assert isinstance(parts, tuple)
    made = dataclasses.replace(new(*parts), type="sheet")
    assert not isinstance(run(opened.store.make(made)), Failure)
    yield opened
    opened.connection.close()


def context(world: World, *forms: ArtifactForm) -> LinkContext:
    changes = artifact_parts.ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {form.type: form for form in forms},
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    things = things_with({"artifact": ArtifactReader(world.library)})
    own = OwnParts([things, ArtifactParts(world.library), ChangeParts(changes)])
    log = SqliteEventLog(world.connection, {}, 200_000)
    return dataclasses.replace(context_of(log), own=own)


def pressed(
    world: World,
    *changes: ArtifactChangeAsked,
    version: int = 1,
    request: str = "request-1",
    artifact: str = ARTIFACT,
    forms: tuple[ArtifactForm, ...] = (FORM,),
) -> object:
    """Give what one press answers, its change made as the act runner makes it."""
    params = ArtifactChangeParams(
        artifact=artifact, version=version, changes=changes, request_id=request
    )
    plan = run(artifact_change(context(world, *forms), params, "Lamplighter"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def cell(row: str, column: str, text: str) -> ArtifactChangeAsked:
    return ArtifactChangeAsked(kind="write", part=row, text=json.dumps({column: text}))


def rows(world: World) -> list[list[object]]:
    (table,) = read_sheet(world.now().parts)
    names = [column.part_id for column in table.columns]
    return [[row.cells.get(name) for name in names] for row in table.rows]


def row(world: World, number: int) -> str:
    return read_sheet(world.now().parts)[0].rows[number].part_id


def test_a_typed_cell_is_saved_as_yours_and_leaves_the_rest(world: World) -> None:
    found = pressed(world, cell(row(world, 0), "Amount", "$46.50"))
    assert isinstance(found, ArtifactChangeReturns) and found.version == 2
    assert rows(world) == [["Alma", 46.5, None], ["Taxi", 22, None]]
    versions = run(world.library.versions(ARTIFACT))
    assert isinstance(versions, tuple)
    newest = max(versions, key=lambda each: each.version)
    assert isinstance(newest, ArtifactVersion) and newest.by == ByYou("Lamplighter")
    more = pressed(world, cell(row(world, 0), "Paid", "x"), version=2, request="next")
    assert isinstance(more, ArtifactChangeReturns) and more.version == 3
    assert rows(world)[0] == ["Alma", 46.5, True]
    # What it says already makes no version.
    again = pressed(
        world, cell(row(world, 0), "Amount", "46.5"), version=3, request="request-2"
    )
    assert isinstance(again, ArtifactChangeReturns) and again.version == 3


def test_a_change_that_can_t_be_worked_out_saves_nothing_and_says_why(
    world: World,
) -> None:
    # A Failure of an act ends the service, and no store has failed here.
    amount = read_sheet(world.now().parts)[0].columns[1].part_id
    rule = ArtifactChangeAsked(kind="write", part=amount, text='{"set": "=[Amount]*2"}')
    heavy = SheetForm(FailingCalculator(), lambda: TODAY)
    found = pressed(world, rule, forms=(heavy,))
    assert isinstance(found, Refusal) and found.reason == "bad_change"
    assert found.message.text == "This sheet takes too long."
    assert world.now().version == 1


def test_a_press_sent_twice_saves_once(world: World) -> None:
    # The second comes after a kill between the save and the act's own note.
    more = ArtifactChangeAsked(
        kind="add", after="last", text='{"rows": [{"Where": "Bar"}]}'
    )
    first = pressed(world, more)
    assert isinstance(first, ArtifactChangeReturns) and first.version == 2
    assert pressed(world, more) == first
    assert [line[0] for line in rows(world)] == ["Alma", "Taxi", "Bar"]


def test_only_the_same_cell_changed_meanwhile_clashes(world: World) -> None:
    first, amount = row(world, 0), read_sheet(world.now().parts)[0].columns[1].part_id
    world.saved(WriteCells(first, 1, {amount: 5}))
    clash = pressed(world, cell(first, "Amount", "6"))
    assert isinstance(clash, Refusal) and clash.reason == "changed_since_shown"
    beside = pressed(world, cell(first, "Paid", "true"), request="request-2")
    assert isinstance(beside, ArtifactChangeReturns) and beside.version == 3
    assert rows(world)[0] == ["Alma", 5, True]


def test_what_cannot_be_saved_says_why_in_words_for_you(world: World) -> None:
    first = row(world, 0)
    wrong = pressed(world, cell(first, "Paid", "true"), cell(first, "Amount", "lots"))
    assert isinstance(wrong, Refusal) and wrong.reason == "bad_change"
    assert wrong.message.text == "lots in Amount is no number. Write it as 1234.5."
    # All of the changes are saved, or none.
    assert rows(world)[0] == ["Alma", 30, None]
    for asked, reason in (
        (
            pressed(world, cell(first, "Paid", "true"), artifact="a-ffffffffffff"),
            "no_such",
        ),
        (pressed(world, cell(first, "Paid", "true"), version=9), "no_such"),
        (pressed(world, cell(first, "Paid", "true"), forms=()), "bad_request"),
        (pressed(world), "bad_request"),
        (
            pressed(world, *[cell(first, "Paid", "true")] * (MOST_CHANGES + 1)),
            "bad_request",
        ),
        (pressed(world, cell("p-ffffffffffff", "Paid", "true")), "bad_change"),
    ):
        assert isinstance(asked, Refusal) and asked.reason == reason


def looked(
    world: World, look: OfferedLook, version: int, request: str = "request-1"
) -> object:
    """Give what a press on one of the offered looks answers."""
    params = ArtifactLookParams(
        artifact=ARTIFACT, version=version, look=look, request_id=request
    )
    plan = run(artifact_look(context(world, FORM), params, "Lamplighter"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def test_an_offered_look_is_a_version_of_yours_and_keeps_the_words(
    world: World,
) -> None:
    before = rows(world)
    first = looked(world, "letter", 1)
    assert isinstance(first, ArtifactLookReturns) and first.version == 2
    assert world.now().look == LETTER and rows(world) == before
    # Sent twice, after a kill came before the act's own note, it saves once.
    assert looked(world, "letter", 1) == first
    # The look it has already makes no version.
    same = looked(world, "letter", 2, "request-2")
    assert isinstance(same, ArtifactLookReturns) and same.version == 2
    looked(world, "report", 2, "request-3")
    assert world.now().look == REPORT
    looked(world, "plain", 3, "request-4")
    assert world.now().look == PLAIN


def test_a_look_changed_since_it_was_shown_stays(world: World) -> None:
    theirs = dataclasses.replace(PLAIN, accent="#884400")
    world.saved(SetLook(1, theirs))
    clash = looked(world, "letter", 1)
    assert isinstance(clash, Refusal) and clash.reason == "changed_since_shown"
    assert world.now().look == theirs
