"""Rows read by code out of what a look-up's tool gave."""

import json
from datetime import timedelta, timezone

import pytest

from lamplighter.core.look_up_rows import (
    FoundRows,
    NotRows,
    names_not_there,
    rows_found,
)
from lamplighter.core.sheet import CellForm, SheetColumn
from lamplighter.ports import FilledColumn, JsonObject, JsonValue, SavedLookUp

WEST = timezone(timedelta(hours=-8))
DAY = SheetColumn("p-1", "Day", CellForm("date"), key=True)
WHAT = SheetColumn("p-2", "What", CellForm("text"))
COUNT = SheetColumn("p-3", "Count", CellForm("number"))


def look_up(rows_at: str = "found", **found_at: str) -> SavedLookUp:
    places = found_at or {"day": "day", "what": "what"}
    ids = {"day": "p-1", "what": "p-2", "count": "p-3"}
    columns = tuple(FilledColumn(ids[name], at) for name, at in places.items())
    return SavedLookUp("p-0", "mail__find", {}, rows_at, columns, False, "s-1", "now")


def read(answer: JsonValue, asked: SavedLookUp | None = None) -> FoundRows | NotRows:
    columns = {each.part_id: each for each in (DAY, WHAT, COUNT)}
    return rows_found(json.dumps(answer), asked or look_up(), columns, WEST)


def one(thing: JsonObject, asked: SavedLookUp | None = None) -> JsonObject:
    found = read({"found": [{"day": "2026-01-10", **thing}]}, asked)
    assert isinstance(found, FoundRows), found
    return found.rows[0]


def why(found: FoundRows | NotRows | str | None) -> str:
    assert isinstance(found, NotRows | str), found
    return found.why if isinstance(found, NotRows) else found


@pytest.mark.parametrize(
    ("said", "day"),
    [
        ("2026-01-10", "2026-01-10"),
        ("2026-01-10T22:00:00", "2026-01-10"),
        ("2026-01-11T05:00:00Z", "2026-01-10"),
        ("Sun, 11 Jan 2026 05:00:00 +0000", "2026-01-10"),
        ("1768107600", "2026-01-10"),
        (1768107600000, "2026-01-10"),
        ("next week", "next week"),
    ],
)
def test_a_day_is_the_one_where_you_are(said: JsonValue, day: str) -> None:
    assert one({"day": said})["Day"] == day


def test_places_go_through_things_and_lists() -> None:
    thing: JsonObject = {
        "who": {"name": "Sam"},
        "tags": [{"name": "new"}, {"name": "urgent"}],
    }
    assert one(thing, look_up(day="day", what="who.name"))["What"] == "Sam"
    assert one(thing, look_up(day="day", what="tags.name"))["What"] == "new, urgent"
    assert one(thing, look_up(day="day", what="tags.1.name"))["What"] == "urgent"
    assert one(thing, look_up(day="day", what="tags.7.name"))["What"] is None


def test_text_from_outside_never_becomes_a_formula() -> None:
    assert one({"what": "=1+1"})["What"] == " =1+1"
    assert one({"what": ["=1", "2"]})["What"] == " =1, 2"


def test_a_long_text_is_cut_to_what_a_cell_holds() -> None:
    assert len(str(one({"what": "a" * 40_000})["What"])) == 32_767


def test_what_a_thing_does_not_say_is_empty() -> None:
    assert one({}) == {"Day": "2026-01-10", "What": None}
    assert one({"what": None})["What"] is None


def test_a_number_stays_one() -> None:
    assert one({"n": 4.5}, look_up(day="day", count="n"))["Count"] == 4.5


def test_a_thing_with_no_key_is_left_out_and_counted() -> None:
    found = read({"found": [{"what": "no day"}, {"day": "2026-01-10"}]})
    assert isinstance(found, FoundRows)
    assert (len(found.rows), found.without_key) == (1, 1)


def test_a_column_that_is_gone_is_left_out() -> None:
    asked = json.dumps({"found": [{"day": "2026-01-10", "what": "x"}]})
    found = rows_found(asked, look_up(), {"p-1": DAY}, WEST)
    assert found == FoundRows(({"Day": "2026-01-10"},))


def test_an_answer_that_is_the_list_itself() -> None:
    found = read([{"day": "2026-01-10"}], look_up(""))
    assert isinstance(found, FoundRows)


def test_a_wrong_place_is_told_with_the_places_there_are() -> None:
    answer: JsonObject = {"data": {"items": [1]}, "next": "x"}
    told = why(read(answer, look_up("items")))
    assert "no list at items" in told and "data.items" in told
    assert "holds no list" in why(read({"a": 1}, look_up("items")))
    assert "the top" in why(read({"a": [1]}, look_up("")))


def test_a_list_of_another_kind_is_not_one_with_nothing_in_it() -> None:
    assert isinstance(read([1], look_up("found")), NotRows)
    found = read([{"found": [{"day": "2026-01-10"}]}], look_up("0.found"))
    assert isinstance(found, FoundRows)


def test_a_value_that_holds_more_is_told_with_what_it_holds() -> None:
    thing: JsonObject = {"start": {"date": "2026-01-10"}, "day": "2026-01-10"}
    found = read({"found": [thing]}, look_up(day="day", what="start"))
    assert "start.date" in why(found)


@pytest.mark.parametrize("answer", ["Two sessions.", "3", "{", "[" * 100_000])
def test_plain_words_are_no_rows(answer: str) -> None:
    columns = {"p-1": DAY}
    assert "change_artifact" in why(rows_found(answer, look_up(), columns, WEST))
    assert "change_artifact" in why(names_not_there(answer, look_up()))


def test_a_name_that_nothing_has_is_told_with_the_names_there_are() -> None:
    answer = json.dumps(
        {"found": [{"day": "2026-01-10", "from": {"name": "Sam"}, "to": [{"id": 1}]}]}
    )
    told = why(names_not_there(answer, look_up(day="day", what="sender")))
    assert "sender" in told and "day, from.name, to.id" in told


def test_a_name_that_one_thing_has_is_there() -> None:
    answer = json.dumps({"found": [{"day": "2026-01-10"}, {"what": "x"}]})
    assert names_not_there(answer, look_up()) is None
    assert names_not_there('{"found": []}', look_up()) is None
