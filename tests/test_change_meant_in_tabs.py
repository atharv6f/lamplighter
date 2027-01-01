"""A change written loosely is made in the tab it means, as it is without tabs."""

import asyncio
import json

import pytest

from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_tabs import tab_view, tabs_of
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import ArtifactAt, ArtifactForm, ArtifactType, JsonObject
from tests.artifact_forms import CASES, ids_from, made

FORMS: dict[ArtifactType, ArtifactForm] = {
    kind: CASES[kind]().form for kind in ("document", "sheet", "whiteboard", "page")
}
ROUTE = json.dumps(
    {
        "boxes": [
            {"id": "b1", "text": "Home", "group": "Here"},
            {"id": "b2", "text": "Sea"},
        ],
        "arrows": [{"from": "b1", "to": "b2"}],
    }
)
PORT = '{"id": "b3", "text": "Port"}'


def table(name: str) -> JsonObject:
    """Give a table of two people."""
    columns = [{"name": "Who", "key": True}, {"name": "Paid", "type": "number"}]
    rows = [{"Who": "Noor", "Paid": 4}, {"Who": "Ivo", "Paid": 7}]
    return {"name": name, "columns": columns, "rows": rows}


def tab(kind: str, name: str, text: str) -> JsonObject:
    """Give the change that adds a tab."""
    return {"do": "add_tab", "type": kind, "name": name, "text": text}


def done(at: ArtifactAt, *changes: JsonObject) -> object:
    """Ask for the changes."""
    first = 500 + 100 * len(at.parts)
    return asyncio.run(edits_for(FORMS, at, since(at, at), changes, ids_from(first)))


def after(at: ArtifactAt, *changes: JsonObject) -> ArtifactAt:
    """Give the artifact once the changes are made."""
    edited = done(at, *changes)
    assert isinstance(edited, Edited), edited
    return with_edits(at, edited.edits)


def why_not(at: ArtifactAt, *changes: JsonObject) -> str:
    """Give why the changes are refused."""
    refused = done(at, *changes)
    assert isinstance(refused, Refused), refused
    return refused.why


def trip(*more: JsonObject) -> ArtifactAt:
    """Give a document, a whiteboard and a sheet of two tables as three tabs."""
    tables = json.dumps({"tables": [table("May"), table("June")]})
    return after(
        made(FORMS["document"], "# A trip\n\nWe leave on Friday."),
        tab("whiteboard", "Route", ROUTE),
        tab("sheet", "Costs", tables),
        *more,
    )


def text_in(at: ArtifactAt, name: str) -> str:
    """Give all that a tab says."""
    found = next(tab for tab in tabs_of(at) if tab.name == name)
    view, form = tab_view(at, found), FORMS[found.type]
    return form.written(view, form.scope(view, None))


def tab_id(at: ArtifactAt, name: str) -> str:
    """Give the id of a tab."""
    return next(tab.part_id for tab in tabs_of(at) if tab.name == name)


@pytest.mark.parametrize("named", ["whiteboard", "Route", "tab Route", "b2"])
@pytest.mark.parametrize("field", ["part", "after"])
def test_a_tab_or_a_box_in_it_may_be_named_as_it_is_called(
    named: str, field: str
) -> None:
    before = trip()
    now = after(before, {"do": "add", field: named, "new": PORT})
    assert "Port" in text_in(now, "Route")
    for other in ("Document", "Costs"):
        assert text_in(now, other) == text_in(before, other)


def test_a_type_that_two_tabs_have_is_not_chosen_between() -> None:
    at = trip(tab("whiteboard", "Way back", ROUTE))
    for named in ("whiteboard", "b2"):
        add: JsonObject = {"do": "add", "after": named, "text": PORT}
        assert "is no part's id" in why_not(at, add)


def test_what_names_no_tab_is_added_to_none() -> None:
    for place in ({}, {"after": "last"}):
        assert why_not(trip(), {"do": "add", **place, "text": PORT})


def test_the_words_of_a_board_s_tab_can_be_copied_with_their_ids() -> None:
    at = trip()
    board = tab_id(at, "Route")
    shown = asyncio.run(TabbedForm(FORMS, "document").shown(at, board))
    assert isinstance(shown, str) and '"part"' in shown and '"groups"' in shown
    change: JsonObject = {"do": "replace", "part": board, "old": shown}
    now = after(at, {**change, "new": shown.replace("Sea", "Lake")})
    assert "Lake" in text_in(now, "Route")


def test_a_few_new_words_never_take_the_rest_of_a_tab_out() -> None:
    at = trip()
    part = tab_id(at, "Document")
    write: JsonObject = {"do": "write", "part": part, "new": "Saturday"}
    assert "new alone does not say" in why_not(at, write)


def test_what_is_added_to_a_tab_of_two_tables_must_name_one() -> None:
    at = trip()
    rows = json.dumps({"rows": [{"Who": "Marit", "Paid": 3}]})
    costs = tab_id(at, "Costs")
    add: JsonObject = {"do": "add", "part": costs, "text": rows}
    assert "Give the tab's id as part with it" in why_not(at, add)
    more: JsonObject = {**add, "after": "last", "text": json.dumps(table("July"))}
    assert "July" in text_in(after(at, more), "Costs")


def test_a_row_in_a_tab_may_be_named_as_what_it_is_called() -> None:
    at = trip(tab("sheet", "Gifts", json.dumps(table("Gifts"))))
    # Noor has a row in three tables.
    write: JsonObject = {"do": "write", "part": "row Noor", "text": '{"Paid": 5}'}
    assert "is no part's id" in why_not(at, write)
    one = made(FORMS["document"], "# A trip")
    one = after(one, tab("sheet", "Gifts", json.dumps(table("Gifts"))))
    assert '"Paid": 5' in text_in(after(one, write), "Gifts")


def test_rows_for_a_tab_of_one_table_need_no_other_place() -> None:
    at = after(
        made(FORMS["document"], "# A trip"),
        tab("sheet", "Gifts", json.dumps(table("Gifts"))),
    )
    rows = json.dumps({"rows": [{"Who": "Marit", "Paid": 3}]})
    for named in (tab_id(at, "Gifts"), "sheet"):
        now = after(at, {"do": "add", "part": named, "text": rows})
        assert "Marit" in text_in(now, "Gifts")


def test_the_type_it_was_made_as_is_the_tab_that_holds_it() -> None:
    now = after(trip(), {"do": "add", "after": "document", "text": "Bring a lamp."})
    assert text_in(now, "Document").endswith("Bring a lamp.")
