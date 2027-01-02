"""An artifact holds tabs of any type, and a change of one leaves the others alone."""

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_replies import taken_out
from lamplighter.core.artifact_tabs import (
    LONGEST_NAME,
    MOST_TABS,
    tab_view,
    tabs_of,
)
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import (
    TAB,
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    JsonObject,
    ShapePart,
    TakeOutPart,
)
from tests.artifact_forms import ids_from, made
from tests.artifact_kit import open_world

DOCUMENTS = MarkdownDocuments()
SHEETS = SheetForm(IronCalcCalculator(()), lambda: date(2026, 1, 5))
BOARDS = WhiteboardForm()
FORMS: dict[ArtifactType, ArtifactForm] = {
    "document": DOCUMENTS,
    "sheet": SHEETS,
    "whiteboard": BOARDS,
}
PLAN = "# A trip\n\nWe leave on Friday."
COSTS = json.dumps(
    {
        "name": "Costs",
        "columns": [
            {"name": "What", "type": "text"},
            {"name": "Price", "type": "number", "total": "=SUM([Price])"},
            {"name": "Double", "type": "number", "formula": "=[Price]*2"},
        ],
        "rows": [{"What": "Train", "Price": 40}],
    }
)
ROUTE = json.dumps(
    {
        "way": "right",
        "boxes": [{"id": "b1", "text": "Home"}, {"id": "b2", "text": "Sea"}],
        "arrows": [{"from": "b1", "to": "b2"}],
    }
)
_TOLD = 500


def changed(at: ArtifactAt, *changes: JsonObject) -> ArtifactAt:
    """Make the changes and give the artifact after them."""
    done = asked(at, *changes)
    assert isinstance(done, Edited), done
    return with_edits(at, done.edits)


def asked(at: ArtifactAt, *changes: JsonObject) -> object:
    first = _TOLD + 100 * len(at.parts)
    return asyncio.run(edits_for(FORMS, at, since(at, at), changes, ids_from(first)))


def refused(at: ArtifactAt, *changes: JsonObject) -> str:
    done = asked(at, *changes)
    assert isinstance(done, Refused), done
    return done.why


def plan() -> ArtifactAt:
    return made(DOCUMENTS, PLAN)


def trip() -> ArtifactAt:
    """Give a document, a sheet and a whiteboard as three tabs."""
    return changed(
        plan(),
        {"do": "add_tab", "type": "sheet", "name": "Costs", "text": COSTS},
        {"do": "add_tab", "type": "whiteboard", "name": "Route", "text": ROUTE},
    )


def names(at: ArtifactAt) -> list[str]:
    return [tab.name for tab in tabs_of(at)]


def said(at: ArtifactAt, name: str) -> str:
    """Give what one tab says, as its own form writes it."""
    tab = next(each for each in tabs_of(at) if each.name == name)
    view, form = tab_view(at, tab), FORMS[tab.type]
    return form.written(view, form.scope(view, None))


def tab_id(at: ArtifactAt, name: str) -> str:
    return next(tab.part_id for tab in tabs_of(at) if tab.name == name)


def part_with(at: ArtifactAt, words: str) -> str:
    return next(p.part_id for p in at.parts if words in json.dumps(dict(p.body)))


def test_the_second_tab_makes_a_first_one_of_what_was_there() -> None:
    before = plan()
    assert tabs_of(before) == ()
    after = trip()
    assert [(tab.name, tab.type) for tab in tabs_of(after)] == [
        ("Document", "document"),
        ("Costs", "sheet"),
        ("Route", "whiteboard"),
    ]
    # Nothing was written anew: comments and Undo go by the parts' ids.
    first = tab_view(after, tabs_of(after)[0])
    assert [p.part_id for p in first.parts] == [p.part_id for p in before.parts]
    assert said(after, "Document").strip() == PLAN
    assert '"Train"' in said(after, "Costs")
    assert '"Sea"' in said(after, "Route")


def test_the_store_keeps_tabs_and_finds_the_words_of_a_copy(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    parts = DOCUMENTS.read("Bread", ids_from(1))
    assert isinstance(parts, tuple)
    world.make(*parts)

    def save(change: JsonObject) -> ArtifactAt:
        done = asked(world.now(), change)
        assert isinstance(done, Edited), done
        world.saved(*done.edits)
        # What is worked out before a save is what the store then has.
        assert names(world.now()) == names(done.at)
        return world.now()

    add = {"do": "add_tab", "type": "document", "name": "Two", "text": "Ripe plums"}
    save(add)
    now = save({"do": "copy_tab", "part": tab_id(world.now(), "Two"), "name": "Three"})
    assert names(now) == ["Document", "Two", "Three"]
    now = save({"do": "remove", "part": tab_id(now, "Two")})
    found = asyncio.run(world.library.find("plums", 5, kept_here=True))
    assert isinstance(found, tuple)
    assert [each.part_id for each in found] == [part_with(now, "plums")]


@pytest.mark.parametrize("kind", FORMS)
def test_a_tab_without_a_text_starts_empty_and_can_be_changed(
    kind: ArtifactType,
) -> None:
    after = changed(plan(), {"do": "add_tab", "type": kind})
    assert names(after) == ["Document", "Tab 2"]
    tab = tabs_of(after)[1]
    view = tab_view(after, tab)
    assert view.head.type == kind
    assert view.parts
    form = FORMS[kind]
    assert isinstance(form.written(view, form.scope(view, None)), str)
    assert asyncio.run(form.faults(view)) == ()


def test_tabs_can_be_put_first_after_one_and_moved() -> None:
    at = trip()
    new: JsonObject = {"do": "add_tab", "type": "document", "text": "x"}
    first = changed(at, {**new, "name": "Start", "after": "first"})
    assert names(first) == ["Start", "Document", "Costs", "Route"]
    # A part in a tab stands for its tab.
    beside = {**new, "name": "Notes", "after": part_with(at, "Friday")}
    assert names(changed(at, beside)) == ["Document", "Notes", "Costs", "Route"]
    route, plan_tab = tab_id(at, "Route"), tab_id(at, "Document")
    moved = changed(at, {"do": "move", "part": route, "before": plan_tab})
    assert names(moved) == ["Route", "Document", "Costs"]
    assert said(moved, "Route") == said(at, "Route")
    last = changed(at, {"do": "move", "part": plan_tab, "after": "last"})
    assert names(last) == ["Costs", "Route", "Document"]


def test_a_tab_gets_another_name_that_no_other_has() -> None:
    at = trip()
    rename = {"do": "name_tab", "part": tab_id(at, "Costs")}
    assert names(changed(at, {**rename, "name": " Money  spent "}))[1] == "Money spent"
    assert "already" in refused(at, {**rename, "name": "ROUTE"})
    assert str(LONGEST_NAME) in refused(at, {**rename, "name": "x" * 61})
    assert str(LONGEST_NAME) in refused(at, {**rename, "name": "  "})
    # Its own name in other letters is no other tab's.
    assert names(changed(at, {**rename, "name": "COSTS"}))[1] == "COSTS"
    done = asked(at, {**rename, "name": "Costs"})
    assert isinstance(done, Edited) and done.edits == ()
    inside = {"do": "name_tab", "part": part_with(at, "Friday"), "name": "X"}
    assert "part of a tab" in refused(at, inside)


def test_a_copy_of_a_tab_stands_after_it_and_names_its_own_parts() -> None:
    at = trip()
    after = changed(at, {"do": "copy_tab", "part": tab_id(at, "Costs")})
    assert names(after) == ["Document", "Costs", "Costs 2", "Route"]
    assert said(after, "Costs 2") == said(at, "Costs")
    # A new price in the copy is added up in the copy alone.
    row = tab_view(after, tabs_of(after)[2]).parts[-1].part_id
    new = changed(after, {"do": "write", "part": row, "text": '{"Price": 7}'})
    results = asyncio.run(TabbedForm(FORMS, "document").results(new))
    assert isinstance(results, tuple)
    assert any(each.startswith("Costs:") and "40" in each for each in results)
    assert any(each.startswith("Costs 2:") and "7" in each for each in results)
    board = changed(at, {"do": "copy_tab", "part": tab_id(at, "Route"), "name": "R"})
    assert said(board, "R") == said(at, "Route")


def test_the_only_thing_there_is_can_be_copied_without_naming_it() -> None:
    after = changed(plan(), {"do": "copy_tab", "name": "Second"})
    assert names(after) == ["Document", "Second"]
    assert said(after, "Second") == said(after, "Document")
    assert "part of a tab" in refused(after, {"do": "copy_tab"})


def test_a_removed_tab_takes_all_that_is_in_it_but_the_last_one_stays() -> None:
    at = trip()
    left = changed(
        at,
        {"do": "remove", "part": tab_id(at, "Costs")},
        {"do": "remove", "part": tab_id(at, "Route")},
    )
    assert names(left) == ["Document"]
    assert len(left.parts) == 1 + len(plan().parts)
    last = {"do": "remove", "part": tab_id(left, "Document")}
    assert "everything there is" in refused(left, last)


def test_a_tab_is_not_left_empty() -> None:
    at = changed(plan(), {"do": "add_tab", "type": "document", "text": "Only this."})
    why = refused(at, {"do": "remove", "part": part_with(at, "Only")})
    assert '"Tab 2"' in why


def test_a_tab_that_you_emptied_stops_no_change_in_another() -> None:
    at = changed(plan(), {"do": "add_tab", "type": "document", "text": "Only this."})
    at = with_edits(at, [TakeOutPart(part_with(at, "Only"), at.version)])
    part = part_with(at, "Friday")
    changed(at, {"do": "write", "part": part, "text": "Another word."})


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"type": "poem", "name": "X"}, "one of document, sheet, whiteboard"),
        ({"type": "sheet", "name": "Route"}, "already"),
        # One that was not told how to write a sheet is told now.
        ({"type": "sheet", "name": "X", "text": "Costs: 40"}, SHEETS.how_to),
        ({"type": "whiteboard", "name": "X", "text": "Home"}, BOARDS.how_to),
    ],
)
def test_a_tab_that_can_not_be_added_says_why(change: JsonObject, says: str) -> None:
    assert says in refused(trip(), {"do": "add_tab", **change})


@pytest.mark.parametrize(
    ("text", "kind"),
    [(COSTS, "sheet"), (f'{{"tables": [{COSTS}]}}', "sheet"), (ROUTE, "whiteboard")],
)
def test_a_tab_whose_text_shows_its_type_needs_no_type(text: str, kind: str) -> None:
    at = changed(plan(), {"do": "add_tab", "name": "New", "text": text})
    assert [tab.type for tab in tabs_of(at)] == ["document", kind]
    assert "needs type" in refused(plan(), {"do": "add_tab", "text": "Ripe plums"})


def test_a_box_that_a_new_text_leaves_out_is_named() -> None:
    at = trip()
    form = TabbedForm(FORMS, at.head.type)
    route = next(tab.part_id for tab in tabs_of(at) if tab.name == "Route")
    less = {"boxes": json.loads(ROUTE)["boxes"][:1]}
    now = changed(at, {"do": "write", "part": route, "text": json.dumps(less)})
    first, *others = [box["text"] for box in json.loads(ROUTE)["boxes"]]
    gone = taken_out(at, now, form)
    assert {f"- box: {other}" for other in others} <= set(gone)
    assert f"- box: {first}" not in gone
    assert taken_out(at, at, form) == []


def test_there_is_a_most_of_tabs() -> None:
    more: JsonObject = {"do": "add_tab", "type": "document"}
    full = changed(plan(), *[more] * (MOST_TABS - 1))
    assert len(names(full)) == MOST_TABS
    assert str(MOST_TABS) in refused(full, more)
    assert str(MOST_TABS) in refused(
        full, {"do": "copy_tab", "part": part_with(full, "Friday")}
    )


def test_a_change_goes_to_the_form_of_its_own_tab() -> None:
    at = trip()
    after = changed(
        at,
        {
            "do": "replace",
            "old": "Friday",
            "new": "Monday",
            "part": part_with(at, "Friday"),
        },
        {"do": "write", "part": part_with(at, "Train"), "text": '{"Price": 55}'},
        {"do": "add", "after": part_with(at, "Friday"), "text": "Bring water."},
        {"do": "add", "part": tab_id(at, "Document"), "after": "first", "text": "Hi."},
        {"do": "add", "after": tab_id(at, "Document"), "text": "The end."},
    )
    assert said(after, "Document").strip() == (
        "Hi.\n\n# A trip\n\nWe leave on Monday.\n\nBring water.\n\nThe end."
    )
    assert "55" in said(after, "Costs")
    assert said(after, "Route") == said(at, "Route")


def test_a_whole_tab_is_written_anew_and_the_others_stay() -> None:
    at = trip()
    write = {"do": "write", "part": tab_id(at, "Document"), "text": "# Later"}
    after = changed(at, write)
    assert said(after, "Document").strip() == "# Later"
    assert said(after, "Costs") == said(at, "Costs")
    assert "Name the part" in refused(at, {"do": "write", "text": "# Later"})
    assert "Name the part" in refused(at, {"do": "add", "after": "last", "text": "x"})


def test_a_part_stays_in_its_tab() -> None:
    at = trip()
    friday, row = part_with(at, "Friday"), part_with(at, "Train")
    for beside in (row, tab_id(at, "Costs"), tab_id(at, "Document")):
        why = refused(at, {"do": "move", "part": friday, "after": beside})
        assert "stays in its tab" in why
    tab = {"do": "move", "part": tab_id(at, "Costs"), "after": friday}
    assert "stays in its tab" in refused(at, tab)
    first = changed(at, {"do": "move", "part": friday, "after": "first"})
    assert said(first, "Document").startswith("We leave")
    assert names(first) == names(at)


def test_reading_names_every_tab_and_one_part_is_read_alone() -> None:
    form, at = TabbedForm(FORMS, "document"), trip()
    whole = asyncio.run(form.shown(at, None))
    assert isinstance(whole, str)
    for tab in tabs_of(at):
        assert f'{tab.part_id} tab, {tab.type}: "{tab.name}"' in whole
    assert "We leave on Friday." in whole and '"Home"' in whole
    alone = asyncio.run(form.shown(at, tab_id(at, "Costs")))
    assert isinstance(alone, str)
    assert "Train" in alone and "Friday" not in alone
    part = asyncio.run(form.shown(at, part_with(at, "Friday")))
    assert isinstance(part, str)
    assert "Friday" in part and "A trip" not in part


def test_a_long_one_is_read_as_a_list_of_its_tabs() -> None:
    long = "\n\n".join(["We walk along the shore for a while."] * 700)
    add: JsonObject = {"do": "add_tab", "type": "document", "name": "Log", "text": long}
    at = changed(plan(), add, {**add, "name": "Log 2"})
    listed = asyncio.run(TabbedForm(FORMS, "document").shown(at, None))
    assert isinstance(listed, str)
    assert '"Log 2"' in listed
    assert "shore" not in listed


def test_a_tab_is_named_in_what_is_said_of_a_change() -> None:
    form, at = TabbedForm(FORMS, "document"), trip()
    tab = next(p for p in at.parts if p.kind == TAB and p.name == "Costs")
    assert (form.word(at, tab), form.label(at, tab.part_id)) == (TAB, "Costs")
    row = next(p for p in at.parts if p.part_id == part_with(at, "Train"))
    assert form.word(at, row) == "row"
    assert "Train" in form.label(at, row.part_id)


def test_a_tab_is_not_laid_out_by_hand_but_the_board_in_it_is() -> None:
    form, at = TabbedForm(FORMS, "document"), trip()
    tab = next(p for p in at.parts if p.kind == TAB)
    assert form.arranged(at, tab, {"name": "X"}, ids_from(900)) is None
    box = next(p for p in at.parts if p.part_id == part_with(at, "Sea"))
    board = next(p for p in at.parts if p.kind == "board")
    asked: JsonObject = {"boxes": {box.part_id: {"color": "blue"}}}
    edits = form.arranged(at, board, asked, ids_from(900))
    assert isinstance(edits, tuple)
    assert [e.part_id for e in edits if isinstance(e, ShapePart)] == [box.part_id]
