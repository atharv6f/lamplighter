"""A change that a model wrote loosely is made when it can mean only one thing.

Most forms here are those a model on a Mac wrote, each of which was refused once.
"""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import ArtifactAt, JsonObject, JsonValue, TakeOutPart
from tests.artifact_forms import CASES, ids_from, made

LETTER = (
    "# Party\n\nWe start at noon.\n\n## Bring\n\n- A chair\n- Soup\n\n## Ask\n\nMarit."
)
STEPS: JsonObject = {
    "way": "down",
    "boxes": [
        {"id": "b1", "text": "Order comes in", "group": "Shop"},
        {"id": "b2", "text": "Courier brings it"},
    ],
    "arrows": [{"from": "b1", "to": "b2"}],
}
BACK = '{"id": "b3", "text": "Customer sends it back", "shape": "box"}'
TO_BACK = '{"from": "b2", "to": "b3", "text": "return"}'


def after(at: ArtifactAt, *changes: JsonObject) -> str:
    """Give all of the artifact once the changes are made."""
    form = CASES[at.head.type]().form
    done = _done(at, changes)
    assert isinstance(done, Edited), done
    now = with_edits(at, done.edits)
    return form.written(now, form.scope(now, None))


def why_not(at: ArtifactAt, *changes: JsonObject) -> str:
    """Give why the changes are refused."""
    done = _done(at, changes)
    assert isinstance(done, Refused), done
    return done.why


def _done(at: ArtifactAt, changes: Sequence[JsonObject]) -> object:
    form = CASES[at.head.type]().form
    return asyncio.run(edits_for(form, at, since(at, at), changes, ids_from(900)))


def letter() -> ArtifactAt:
    """Give a document with two headings and a list."""
    return made(CASES["document"]().form, LETTER)


def steps() -> ArtifactAt:
    """Give a whiteboard of two boxes, the first in a group."""
    return made(CASES["whiteboard"]().form, json.dumps(STEPS))


def id_of(at: ArtifactAt, words: str) -> str:
    """Give the id of the part with these words."""
    form = CASES[at.head.type]().form
    return next(p.part_id for p in at.parts if form.label(at, p.part_id) == words)


# --- words under `new`


@pytest.mark.parametrize("texts", [("new",), ("new", "text")])
def test_a_write_and_an_add_may_give_their_words_as_new(texts: tuple[str, ...]) -> None:
    at = letter()
    words = {name: "Ask Ivo." for name in texts}
    marit = id_of(at, "Marit.")
    assert after(at, {"do": "write", "part": marit, **words}) == LETTER.replace(
        "Marit.", "Ask Ivo."
    )
    assert after(at, {"do": "add", "after": marit, **words}) == f"{LETTER}\n\nAsk Ivo."


@pytest.mark.parametrize("do", ["write", "add"])
def test_an_empty_new_beside_the_text_says_nothing(do: str) -> None:
    at = letter()
    place = "part" if do == "write" else "after"
    marit = id_of(at, "Marit.")
    assert "Ask Ivo." in after(
        at, {"do": do, place: marit, "text": "Ask Ivo.", "new": ""}
    )


@pytest.mark.parametrize(
    ("part", "new"),
    [
        (None, "We start at one."),
        (None, "## Bring\n\n- A cup"),
        ("Bring", "Bring a chair and soup."),
        ("Bring", "## What to take"),
    ],
)
def test_a_few_new_words_never_take_the_rest_out(part: str | None, new: str) -> None:
    at = letter()
    where: JsonObject = {} if part is None else {"part": id_of(at, part)}
    said = why_not(at, {"do": "write", **where, "new": new})
    assert "give all of it in text" in said and "replace with old and new" in said


def test_a_whole_text_under_new_is_read_as_the_text() -> None:
    at = letter()
    section = "## Take\n\n- A cup"
    write: JsonObject = {"do": "write", "part": id_of(at, "Bring"), "new": section}
    assert section in after(at, write) and "Soup" not in after(at, write)
    assert after(at, {"do": "write", "new": "# Party\n\nIt is off."}).endswith("off.")
    board = json.dumps({"boxes": [{"id": "b1", "text": "Order"}]})
    for text in (board, f"```json\n{board}\n```"):
        said = after(steps(), {"do": "write", "part": "whiteboard", "new": text})
        assert len(json.loads(said)["boxes"]) == 1


@pytest.mark.parametrize("do", ["write", "add"])
def test_two_texts_that_differ_are_never_chosen_between(do: str) -> None:
    at = letter()
    said = why_not(at, {"do": do, "after": "last", "new": "Ask Ivo.", "text": "Ivo."})
    assert f"{do} takes its words in text alone" in said


@pytest.mark.parametrize("name", ["new", "text"])
def test_a_write_with_old_words_is_not_taken_for_the_whole_part(name: str) -> None:
    at = letter()
    part = id_of(at, "We start at noon.")
    said = why_not(at, {"do": "write", "part": part, "old": "noon", name: "one"})
    assert "use replace with old and new" in said


@pytest.mark.parametrize("name", list(CASES))
def test_no_words_at_all_never_empty_anything(name: str) -> None:
    case = CASES[name]()
    at = made(case.form, case.text)
    assert why_not(at, {"do": "write", "new": ""})
    assert why_not(at, {"do": "add", "after": "last", "new": ""})


# --- the type in place of an id


@pytest.mark.parametrize("name", list(CASES))
def test_the_type_in_place_of_an_id_is_all_of_it(name: str) -> None:
    case = CASES[name]()
    at = made(case.form, case.text)
    whole = case.form.written(at, case.form.scope(at, None))
    wanted = whole.replace(case.old, case.new)
    write: JsonObject = {"do": "write", "part": name, "text": wanted}
    words: JsonObject = {"do": "replace", "part": name, "old": case.old}
    assert after(at, write) == wanted
    assert after(at, {**words, "new": case.new}) == wanted
    assert "is no part's id" in why_not(at, {"do": "remove", "part": name})


@pytest.mark.parametrize("named", ["part", "after"])
def test_what_is_added_to_the_type_stands_at_the_end(named: str) -> None:
    at = letter()
    assert after(at, {"do": "add", named: "document", "text": "Bye."}) == (
        f"{LETTER}\n\nBye."
    )
    before = why_not(at, {"do": "add", "before": "document", "text": "Bye."})
    assert "is no part's id" in before


# --- a part that an earlier change of the call took out


def test_a_heading_and_each_part_under_it_can_be_taken_out_at_once() -> None:
    at = letter()
    out: list[JsonObject] = [
        {"do": "remove", "part": id_of(at, words)}
        for words in ("Bring", "A chair", "Soup")
    ]
    assert after(at, *out) == "# Party\n\nWe start at noon.\n\n## Ask\n\nMarit."


def test_a_new_text_is_not_taken_out_by_a_remove_after_it() -> None:
    at = letter()
    write: JsonObject = {
        "do": "write",
        "part": id_of(at, "Bring"),
        "text": "## Bring\n\n- A chair and a cup",
    }
    chair: JsonObject = {"do": "remove", "part": id_of(at, "A chair")}
    soup: JsonObject = {"do": "remove", "part": id_of(at, "Soup")}
    said = why_not(at, write, chair)
    assert "wrote" in said and "leave this remove out" in said
    # What the new text leaves out is gone, so to take that out asks nothing more.
    assert "A chair and a cup" in after(at, write, soup)
    marit: JsonObject = {"do": "remove", "part": id_of(at, "Marit.")}
    assert "Marit" not in after(at, write, marit)


def test_other_changes_of_a_part_taken_out_are_told_what_did_it() -> None:
    at = letter()
    soup = id_of(at, "Soup")
    said = why_not(
        at,
        {"do": "remove", "part": id_of(at, "Bring")},
        {"do": "write", "part": soup, "text": "- Stew"},
    )
    assert f"An earlier change of this call takes {soup} out." in said
    assert "Read the artifact again" not in said


def test_a_part_somebody_else_took_out_is_never_passed_over() -> None:
    before = letter()
    soup = id_of(before, "Soup")
    now = replace(with_edits(before, (TakeOutPart(soup, 1),)), version=2)
    out: JsonObject = {"do": "remove", "part": soup}
    form = CASES["document"]().form
    done = asyncio.run(edits_for(form, now, since(before, now), [out], ids_from(900)))
    assert isinstance(done, Refused) and "taken out since you read it" in done.why


# --- a sheet, where what a text leaves out stays


def table(name: str) -> JsonObject:
    """Give a made-up table of two rows."""
    columns: list[JsonValue] = [{"name": "Who", "key": True}, {"name": "Brings"}]
    rows: list[JsonValue] = [["Noor", "Tea"], ["Ivo", "Bread"]]
    return {"name": name, "columns": columns, "rows": rows}


def sheet(*names: str) -> ArtifactAt:
    """Give a sheet with these tables."""
    return made(
        CASES["sheet"]().form, json.dumps({"tables": [table(name) for name in names]})
    )


def test_a_table_can_be_written_and_one_of_its_rows_taken_out() -> None:
    at = sheet("May")
    note: JsonObject = {
        "do": "write",
        "part": id_of(at, "May"),
        "text": '{"note": "Spring"}',
    }
    said = after(at, note, {"do": "remove", "part": id_of(at, "Noor")})
    assert "Spring" in said and "Ivo" in said and "Noor" not in said


@pytest.mark.parametrize("named", ["part", "after"])
def test_what_is_added_to_a_sheet_of_two_tables_must_name_one(named: str) -> None:
    more = '{"rows": [["Marit", "Soup"]]}'
    add: JsonObject = {"do": "add", named: "sheet", "text": more}
    assert "Marit" in after(sheet("May"), add)
    two = sheet("May", "June")
    may = id_of(two, "May")
    said = why_not(two, add)
    assert f"May is {may}, June is {id_of(two, 'June')}" in said
    tables = json.loads(after(two, {"do": "add", "part": may, "text": more}))["tables"]
    assert [len(each["rows"]) for each in tables] == [3, 2]


# --- one box or one arrow for a whiteboard


@pytest.mark.parametrize("place", [{}, {"after": "last"}, {"part": "whiteboard"}])
def test_a_box_and_its_arrow_are_added_each_alone(place: JsonObject) -> None:
    said = json.loads(
        after(
            steps(),
            {"do": "add", **place, "text": BACK},
            {"do": "add", **place, "new": TO_BACK},
        )
    )
    assert said["boxes"][-1] == {"id": "b3", "text": "Customer sends it back"}
    assert said["arrows"][-1] == {"from": "b2", "to": "b3", "text": "return"}
    assert said["boxes"][:-1] == STEPS["boxes"] and said["way"] == "down"


@pytest.mark.parametrize(
    "text",
    [
        f"{BACK}\n{TO_BACK}",
        f"[{BACK}, {TO_BACK}]",
        f"```json\n{BACK},\n{TO_BACK}\n```",
        f'{{"boxes": [{BACK}]}}\n{{"arrows": [{TO_BACK}]}}',
        f"A new step [return]: {BACK}, {TO_BACK} for [b2].",
    ],
)
def test_boxes_and_arrows_may_stand_one_after_another(text: str) -> None:
    said = json.loads(after(steps(), {"do": "add", "text": text}))
    assert [box["id"] for box in said["boxes"]] == ["b1", "b2", "b3"]
    assert said["arrows"][-1]["text"] == "return"


def test_an_arrow_may_name_a_box_by_its_part_s_id() -> None:
    at = steps()
    ends = json.dumps({"from": id_of(at, "Courier brings it"), "to": "b3"})
    said = json.loads(after(at, {"do": "add", "text": f"{BACK}\n{ends}"}))
    assert said["arrows"][-1] == {"from": "b2", "to": "b3"}


@pytest.mark.parametrize(
    "text",
    [
        "Customer sends it back",
        "b3|Customer sends it back|box\narrows|b2->b3",
        f"{BACK} and it is drawn with {TO_BACK}",
        f"{BACK}\n{TO_BACK[:-5]}",
        f"[{BACK}, 3]",
    ],
)
def test_what_is_no_box_and_no_arrow_is_told_how_to_add_one(text: str) -> None:
    said = why_not(steps(), {"do": "add", "text": text})
    example = '{"boxes": [{"id": "b3", "text": "..."}], "arrows": [{"from": "b2", "to"'
    assert "Give only what is new" in said and example in said


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ('{"text": "Customer sends it back"}', 'needs an "id"'),
        ('{"from": "b2", "text": "return"}', 'needs "from" and "to"'),
        (TO_BACK, "there is no box b3"),
        ('{"id": "b2", "text": "Customer"}', "such as b3"),
        (f"{BACK}\n{BACK}", "two boxes with the id b3"),
    ],
)
def test_a_box_or_an_arrow_that_lacks_something_says_what(text: str, says: str) -> None:
    assert says in why_not(steps(), {"do": "add", "text": text})


def test_only_a_whiteboard_needs_no_place_for_what_is_added() -> None:
    said = why_not(letter(), {"do": "add", "text": "Bye."})
    assert "Give after or before" in said and "first or last" in said
