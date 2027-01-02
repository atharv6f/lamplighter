"""A change that a model wrote loosely is made when it can mean only one thing.

Most forms here are those a model on a Mac wrote, each of which was refused once.
"""

import asyncio
import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import cast

import pytest

from lamplighter.core.artifact_changes import (
    Edited,
    Refused,
    edits_for,
    edits_that_fit,
    since,
)
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    JsonObject,
    JsonValue,
    TakeOutPart,
)
from tests.artifact_forms import CASES, ids_from, made
from tests.slides.kit import DECK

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


type Forms = Mapping[ArtifactType, ArtifactForm]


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
    forms: Forms = {at.head.type: CASES[at.head.type]().form}
    return asyncio.run(edits_for(forms, at, since(at, at), changes, ids_from(900)))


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
        ("We start at noon.", "one"),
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
    whole = "# Party\n\nIt is off until May. Marit will write to all of you then."
    assert after(at, {"do": "write", "new": whole}) == whole
    boxes = cast(list[JsonValue], STEPS["boxes"])
    board = json.dumps({**STEPS, "boxes": [*boxes, json.loads(BACK)]})
    for text in (board, f"```json\n{board}\n```"):
        said = after(steps(), {"do": "write", "part": "whiteboard", "new": text})
        assert len(json.loads(said)["boxes"]) == 3
    deck = made(CASES["slides"]().form, DECK)
    fewer = DECK.replace("On 9 of 10", "On 8 of 10")
    assert "On 8 of 10" in after(deck, {"do": "write", "new": fewer})


def test_only_the_new_boxes_never_take_the_others_out() -> None:
    more = json.dumps(
        {
            "boxes": [
                {"id": f"b{n}", "text": "The customer signs for it"} for n in (3, 4, 5)
            ]
        }
    )
    at = steps()
    for part in ("whiteboard", id_of(at, "Courier brings it")):
        said = why_not(at, {"do": "write", "part": part, "new": more})
        assert "use add" in said


def test_a_piece_of_a_page_is_not_taken_for_the_page() -> None:
    case = CASES["page"]()
    at = made(case.form, case.text)
    piece = f"<p>{'The tip is not in it. ' * 20}</p>"
    assert "give all of it in text" in why_not(at, {"do": "write", "new": piece})
    whole = case.text.replace(case.old, case.new)
    assert after(at, {"do": "write", "new": whole}) == whole


def test_words_of_a_page_are_found_whatever_their_place_is_called() -> None:
    case = CASES["page"]()
    at = made(case.form, case.text)
    words: JsonObject = {"do": "replace", "part": "script", "old": case.old}
    wanted = case.text.replace(case.old, case.new)
    assert after(at, {**words, "new": case.new}) == wanted
    write: JsonObject = {"do": "write", "part": "script", "text": wanted}
    assert '"script" is no part' in why_not(at, write)
    no_such: JsonObject = {**words, "part": "p-000000000999", "new": case.new}
    assert "No part has the id" in why_not(at, no_such)


def test_a_row_may_give_only_a_cell_as_new() -> None:
    at = sheet("May")
    cell = '{"Brings": "Cake"}'
    long: JsonObject = {
        "do": "write",
        "part": id_of(at, "Noor"),
        "text": json.dumps({"Brings": "Tea with milk for all of us and the children"}),
    }
    said = after(at, long, {"do": "write", "part": id_of(at, "Noor"), "new": cell})
    assert "Noor" in said and "Cake" in said and "Tea" not in said


def test_a_whole_table_may_be_given_as_new() -> None:
    whole = {**table("May"), "note": "Spring"}
    text = f"```json\n{json.dumps(whole)}\n```"
    assert "Spring" in after(sheet("May"), {"do": "write", "new": text})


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
    whole: JsonObject = {"do": "write", "part": "document", "text": "# Party\n\nNo."}
    assert after(at, whole, soup) == "# Party\n\nNo."
    marit: JsonObject = {"do": "remove", "part": id_of(at, "Marit.")}
    assert "Marit" not in after(at, write, marit)


def test_a_part_run_together_with_another_is_not_taken_for_out() -> None:
    at = letter()
    joined: JsonObject = {
        "do": "replace",
        "part": id_of(at, "Bring"),
        "old": "- A chair\n- Soup",
        "new": "- A chair, Soup",
    }
    said = why_not(at, joined, {"do": "remove", "part": id_of(at, "Soup")})
    assert "An earlier change of this call takes" in said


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
    forms: Forms = {before.head.type: CASES["document"]().form}
    done = asyncio.run(edits_for(forms, now, since(before, now), [out], ids_from(900)))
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


def test_cells_for_one_row_with_no_old_words_are_written_in_it() -> None:
    at = sheet("May")
    cell: JsonObject = {"do": "replace", "new": '{"Brings": "Cake"}'}
    said = after(at, {**cell, "part": id_of(at, "Noor")})
    assert "Noor" in said and "Cake" in said and "Tea" not in said and "Ivo" in said
    for more in (
        {},
        {"part": id_of(at, "May")},
        {"part": id_of(at, "Noor"), "new": "Cake"},
    ):
        assert "replace needs old" in why_not(at, {**cell, **more})


@pytest.mark.parametrize("place", [{"part": "sheet"}, {"after": "sheet"}, {}])
def test_what_is_added_to_a_sheet_of_two_tables_must_name_one(
    place: JsonObject,
) -> None:
    more = '{"rows": [["Marit", "Soup"]]}'
    add: JsonObject = {"do": "add", **place, "text": more}
    assert "Marit" in after(sheet("May"), add)
    two = sheet("May", "June")
    may = id_of(two, "May")
    said = why_not(two, add)
    assert "give that table's id as part" in said
    # A table's name can be a stranger's words, and a refusal is read as our own.
    assert "May" not in said and "June" not in said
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
    # A model leaves the "p-" out now and then.
    for written in (ends, ends.replace("p-", "")):
        said = json.loads(after(at, {"do": "add", "text": f"{BACK}\n{written}"}))
        assert said["arrows"][-1] == {"from": "b2", "to": "b3"}


@pytest.mark.parametrize(
    "text",
    [
        "q1: plan the launch",
        "b3: Customer signs → b2",
        "b3: Order comes in\nOrder comes in -> b2",
        "arrow" + " " * 400_000 + "b",
        "a" + "-" * 400_000 + "b",
        "b2 -> b9",
        "b1 -> b2 -> b1",
        "b1 to b2",
        "arrow from b1 to b3, and b3 to b2 with text yes",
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
        (f'{{"boxes": [], "id": "b3", "text": "Back"}}{BACK}', "of its own"),
        (f'{TO_BACK[:-1]}, "shape": "box"}}', "of its own"),
        (BACK * 161, "at most 60 boxes"),
        ('{"id": "b2", "text": "Customer"}', "such as b3"),
        (f"{BACK}\n{BACK}", "two boxes with the id b3"),
    ],
)
def test_a_box_or_an_arrow_that_lacks_something_says_what(text: str, says: str) -> None:
    assert says in why_not(steps(), {"do": "add", "text": text})


@pytest.mark.parametrize(
    "words", ["Customer sends it back", "Please add a box for it", "No changes needed"]
)
def test_words_alone_are_never_drawn(words: str) -> None:
    said = why_not(steps(), {"do": "add", "text": words})
    assert said.startswith("Words alone are not read.") and words in said


def test_words_alone_are_given_back_as_the_box_to_send() -> None:
    at = steps()
    place = id_of(at, "Order comes in")
    words: JsonObject = {"do": "add", "after": place, "new": "The customer signs"}
    said = why_not(at, words)
    given = said[said.index("{") : said.rindex("}") + 1]
    assert json.loads(given) == {
        "boxes": [{"id": "b3", "text": "The customer signs"}],
        "arrows": [{"from": "b1", "to": "b3"}],
    }
    assert "The customer signs" in after(at, {**words, "new": given})
    # No box could hold this, so it is not told to send it.
    assert '"text": "..."' in why_not(at, {**words, "new": "Sign. " * 100})


def test_what_is_new_in_a_document_with_no_place_goes_last() -> None:
    at = letter()
    add: JsonObject = {"do": "add", "text": "## Rain\n\nWe meet in the hall."}
    once = after(at, add)
    assert once.rstrip().endswith("Marit.\n\n## Rain\n\nWe meet in the hall.")
    # A model sends the same once more now and then.
    assert "there already" in why_not(at, add, add)
    assert after(at, add, {**add, "after": "last"}).count("## Rain") == 2


def test_where_a_part_is_moved_to_must_be_given() -> None:
    at = letter()
    said = why_not(at, {"do": "move", "part": id_of(at, "Soup")})
    assert "Give after or before" in said and "first or last" in said


@pytest.mark.parametrize(
    "said",
    [
        ("b3: Customer signs for it", "Arrow: b2 to b3"),
        ("b3: Customer signs for it\nb2 -> b3",),
        ("b3: Customer signs for it\nb2 -> Customer signs for it",),
        ("b3: Customer signs for it", "arrow from b2  to b3"),
        ("b3: Customer signs for it", "Courier brings it --> customer signs for it"),
    ],
)
def test_plain_words_that_name_one_box_or_arrow_are_drawn(said: Sequence[str]) -> None:
    adds: list[JsonObject] = [{"do": "add", "part": "b2", "text": said[0]}]
    adds += [{"do": "add", "after": "b3", "text": each} for each in said[1:]]
    board = json.loads(after(steps(), *adds))
    assert board["boxes"][-1] == {"id": "b3", "text": "Customer signs for it"}
    assert board["arrows"][-1] == {"from": "b2", "to": "b3"}
    assert len(board["boxes"]) == 3 and len(board["arrows"]) == 2


def test_the_words_of_an_arrow_stand_after_its_end() -> None:
    at = steps()
    last = {"from": "b2", "to": "b1", "text": "sent back"}
    for start in ("b2", id_of(at, "Courier brings it")):
        said = after(at, {"do": "add", "text": f"{start} → b1: sent back"})
        assert json.loads(said)["arrows"][-1] == last


def test_an_end_that_two_boxes_could_be_is_not_chosen() -> None:
    for twin, line in (
        ('{"id": "b3", "text": "Order comes in"}', "Order comes in -> b2"),
        ('{"id": "b3", "text": "B2"}', "b1 -> b2"),
        ('{"id": "b3", "text": "b2: paid"}', "b1 -> b2: paid"),
    ):
        arrow: JsonObject = {"do": "add", "text": line}
        said = why_not(steps(), {"do": "add", "text": twin}, arrow)
        assert "Give only what is new" in said


# --- a part by another name than its id


def test_a_box_may_be_named_by_its_own_id_or_without_the_p() -> None:
    at = steps()
    for part in ("b2", id_of(at, "Courier brings it").removeprefix("p-")):
        words: JsonObject = {"do": "replace", "part": part, "old": "Courier"}
        assert "A van brings it" in after(at, {**words, "new": "A van"})
        assert "Courier" not in after(at, {"do": "remove", "part": part})


def test_a_box_s_own_id_is_the_box_the_model_read() -> None:
    before = steps()
    box = id_of(before, "Courier brings it")
    form = CASES["whiteboard"]().form
    boxes = cast(list[JsonValue], STEPS["boxes"])
    other: JsonObject = {"id": "b2", "text": "Somebody else drew this"}
    now = before
    for kept in (boxes[:1], [boxes[0], other]):
        text = json.dumps({"way": "down", "boxes": kept})
        edits = asyncio.run(form.rewrite(now, (), text, ids_from(300 + len(kept))))
        assert isinstance(edits, tuple)
        now = replace(with_edits(now, edits), version=now.version + 1)
    out: JsonObject = {"do": "remove", "part": "b2"}
    forms: Forms = {before.head.type: form}
    done = asyncio.run(edits_for(forms, now, since(before, now), [out], ids_from(900)))
    assert isinstance(done, Refused) and f"{box} was taken out since" in done.why


def test_a_box_whose_id_is_last_does_not_take_the_word_from_the_end() -> None:
    board = {"boxes": [{"id": "last", "text": "Order", "group": "Shop"}]}
    at = made(CASES["whiteboard"]().form, json.dumps(board))
    said = json.loads(after(at, {"do": "add", "after": "last", "text": BACK}))
    assert "group" not in said["boxes"][-1]


def test_a_row_may_be_named_as_what_it_is_called() -> None:
    words: JsonObject = {
        "do": "replace",
        "part": "row noor",
        "old": "Tea",
        "new": "Jam",
    }
    at = sheet("May")
    assert "Jam" in after(at, words)
    assert "Brings" not in after(at, {"do": "remove", "part": "column Brings"})
    for part in ("Noor", "column Noor", "row Nobody"):
        assert "is no part's id" in why_not(at, {**words, "part": part})
    assert "is no part's id" in why_not(sheet("May", "June"), words)


def test_a_name_two_rows_had_is_not_the_one_that_is_left() -> None:
    twice = json.loads(json.dumps(table("May")).replace("Ivo", "Noor"))
    at = made(CASES["sheet"]().form, json.dumps(twice))
    first: JsonObject = {"do": "remove", "part": id_of(at, "Noor")}
    assert "is no part's id" in why_not(at, first, {"do": "remove", "part": "row Noor"})


@pytest.mark.parametrize("key", [True, False])
def test_a_row_s_number_is_not_taken_for_its_name(key: bool) -> None:
    sizes = {"columns": [{"name": "Size", "key": key}], "rows": [["3"], ["5"], ["8"]]}
    at = made(CASES["sheet"]().form, json.dumps({"name": "Shoes", **sizes}))
    assert "is no part's id" in why_not(at, {"do": "remove", "part": "row 3"})


def test_a_row_of_a_table_with_no_key_has_no_name() -> None:
    table = {"columns": [{"name": "Who"}], "rows": [["Noor"], ["Ivo"]]}
    at = made(CASES["sheet"]().form, json.dumps({"name": "May", **table}))
    assert "is no part's id" in why_not(at, {"do": "remove", "part": "row Noor"})


def test_a_text_for_a_sheet_that_is_no_json_is_told_how_to_write_a_row() -> None:
    said = why_not(sheet("May"), {"do": "write", "text": "Noor brings jam."})
    assert '{"rows": [{"its column": "its value"}]}' in said


def test_a_text_for_a_sheet_in_words_is_told_how_to_write_a_column() -> None:
    add: JsonObject = {"do": "add", "text": 'Name of the column "Paid by"'}
    assert '{"name": "its name", "type": "text"}' in why_not(sheet("May"), add)


@pytest.mark.parametrize(
    "text",
    [
        "The new column is: {} It says who paid.",
        "Here it is.\n```json\n{}\n```\nIt says who paid.",
    ],
)
def test_json_for_a_sheet_may_stand_in_a_sentence(text: str) -> None:
    column = '{"name": "Paid by", "type": "text"}'
    add: JsonObject = {"do": "add", "text": text.replace("{}", column)}
    written = after(sheet("May"), {**add, "after": "last"})
    assert "Paid by" in written and "It says" not in written


def test_two_objects_for_a_sheet_are_never_read_as_one() -> None:
    rows = '{"rows": [{"Who": "Ivo"}]} and {"rows": [{"Who": "Marit"}]}'
    add: JsonObject = {"do": "add", "after": "last", "text": rows}
    assert "not JSON" in why_not(sheet("May"), add)


def whole_board(**other: JsonValue) -> JsonObject:
    """Give a change that adds a third box by saying all of the board again."""
    boxes = [*cast(list[JsonValue], STEPS["boxes"]), {"id": "b3", "text": "Signs"}]
    arrows = [*cast(list[JsonValue], STEPS["arrows"]), {"from": "b2", "to": "b3"}]
    said = {"way": "down", "boxes": boxes, "arrows": arrows, **other}
    return {"do": "add", "text": json.dumps(said)}


def test_a_board_said_again_with_more_adds_only_what_is_more() -> None:
    now = json.loads(after(steps(), whole_board()))
    assert [box["id"] for box in now["boxes"]] == ["b1", "b2", "b3"]
    assert [(a["from"], a["to"]) for a in now["arrows"]] == [("b1", "b2"), ("b2", "b3")]


def test_a_board_said_again_with_a_part_left_out_or_changed_is_not_clear() -> None:
    new: JsonObject = {"id": "b3", "text": "Signs"}
    first, second = cast(list[JsonObject], STEPS["boxes"])
    to_new: JsonObject = {"from": "b2", "to": "b3"}
    for other in (
        whole_board(arrows=[to_new]),
        whole_board(boxes=[second, new], arrows=[to_new]),
        whole_board(boxes=[{**first, "text": "An order"}, second, new]),
    ):
        assert "There is a box b2 already" in why_not(steps(), other)


@pytest.mark.parametrize("mark", ["", '"'])
def test_the_two_lists_of_a_board_may_stand_alone(mark: str) -> None:
    lines = (
        f'{mark}boxes{mark}: [{{"id": "b3", "text": "Customer sends it back"}}]\n'
        f'{mark}arrows{mark}: [{{"from": "b2", "to": "b3", "text": "return"}}]'
    )
    now = json.loads(after(steps(), {"do": "add", "after": "b2", "new": lines}))
    assert now["boxes"][2]["text"] == "Customer sends it back"
    assert now["arrows"][1] == {"from": "b2", "to": "b3", "text": "return"}


PAID = {
    "name": "May",
    "columns": [
        {"name": "Who"},
        {"name": "Day", "type": "date"},
        {"name": "Cost", "type": "number"},
        {"name": "Twice", "type": "number", "formula": "=[Cost]*2"},
        {"name": "Paid", "type": "tick"},
    ],
    "rows": [
        {"Who": "Noor", "Day": "2026-05-01", "Cost": 4, "Paid": True},
        {"Who": "Ivo", "Day": "2026-05-02", "Cost": 4, "Paid": False},
    ],
}


def row_as_shown(at: ArtifactAt) -> tuple[str, str]:
    """Give the first row's id and its list, as a reading shows them."""
    shown = asyncio.run(CASES["sheet"]().form.shown(at, None))
    assert isinstance(shown, str)
    line = next(line for line in shown.splitlines() if "Noor" in line)
    part, _, cells = line.partition(" ")
    return part, cells


def test_a_row_may_be_replaced_as_the_list_it_was_shown() -> None:
    at = made(CASES["sheet"]().form, json.dumps(PAID))
    part, old = row_as_shown(at)
    new = old.replace("2026-05-01", "2026-05-09").replace(" 4,", " 5,")
    assert new.count("5,") == 1 and "09" in new
    change: JsonObject = {"do": "replace", "part": part, "old": old}
    rows = json.loads(after(at, {**change, "new": new}))["rows"]
    noor: JsonObject = {"Who": "Noor", "Day": "2026-05-09", "Cost": 5, "Paid": True}
    assert rows == [noor, PAID["rows"][1]]
    emptied = after(at, {**change, "new": old.replace("true", "null")})
    assert "Paid" not in json.loads(emptied)["rows"][0]


def test_a_list_that_is_not_the_row_as_it_is_changes_nothing() -> None:
    at = made(CASES["sheet"]().form, json.dumps(PAID))
    part, old = row_as_shown(at)
    values = json.loads(old)
    for said, new in (
        # Somebody else's number, a worked-out cell, a tick for a 1, a cell too few.
        ([*values[:2], 7, *values[3:]], [*values[:2], 5, *values[3:]]),
        (values, [*values[:3], "9", values[4]]),
        ([*values[:4], 1], [*values[:4], False]),
        (values[:4], ["Marit", *values[1:4]]),
    ):
        change: JsonObject = {"do": "replace", "part": part, "old": json.dumps(said)}
        assert "aren't there" in why_not(at, {**change, "new": json.dumps(new)})


@pytest.mark.parametrize("said", ["whiteboard", "Whiteboard\n"])
def test_a_text_that_only_names_the_type_gives_way_to_new(said: str) -> None:
    box = '{"id": "b3", "text": "Customer signs"}'
    add: JsonObject = {"do": "add", "text": said, "new": box}
    assert "Customer signs" in after(steps(), add)
    other: JsonObject = {**add, "text": "sheet"}
    assert "new says something else" in why_not(steps(), other)


@pytest.mark.parametrize("do", ["add", "remove"])
def test_a_place_in_a_page_is_told_how_to_be_reached(do: str) -> None:
    case = CASES["page"]()
    place: JsonObject = {"after": "each"} if do == "add" else {"part": "each"}
    change: JsonObject = {"do": do, **place, "text": "<p>Tip</p>"}
    said = why_not(made(case.form, case.text), change)
    assert "a line that is there as old, and that line with yours beside it" in said


def test_a_filter_under_new_is_read_as_the_text_of_its_table() -> None:
    at = sheet("May", "June")
    may = id_of(at, "May")
    named = json.dumps({"note": "Paid in cash."})
    written = after(at, {"do": "write", "part": may, "new": named})
    assert "Paid in cash." in written and "June" in written
    # With no table named, all the tables would go but one.
    assert "all of it goes" in why_not(at, {"do": "write", "new": named})


def test_what_is_read_with_ids_can_be_copied_as_the_old_words() -> None:
    groups = json.dumps(STEPS).replace("Shop", 'Shop [1] of \\"two\\"')
    at = made(CASES["whiteboard"]().form, groups)
    shown = asyncio.run(CASES["whiteboard"]().form.shown(at, None))
    assert isinstance(shown, str) and '"groups"' in shown
    words: JsonObject = {"do": "replace", "old": shown}
    new = shown.replace("Courier", "A van")
    assert json.loads(after(at, {**words, "new": new}))["boxes"][1]["text"] == (
        "A van brings it"
    )


def test_after_true_beside_a_part_means_after_that_part() -> None:
    at = letter()
    add: JsonObject = {"do": "add", "after": "true", "text": "- A lamp"}
    chair = id_of(at, "A chair")
    assert "- A chair\n- A lamp\n- Soup" in after(at, {**add, "part": chair})
    assert '"true" is no part' in why_not(at, add)


# --- what is left open, and what is not


def test_a_new_column_written_as_the_table_never_takes_the_others_out() -> None:
    at = sheet("May", "June")
    columns = [{"name": "Paid by", "type": "text"}]
    may = id_of(at, "May")
    write: JsonObject = {
        "do": "write",
        "part": may,
        "text": json.dumps({"columns": columns}),
    }
    assert "leaves out columns that are there" in why_not(at, write)
    # As it is told to do.
    added = after(at, {**write, "do": "add"})
    assert "Paid by" in added and added.count('"Noor"') == 2
    # With rows it says all of the table.
    whole = {"columns": columns, "rows": [{"Paid by": "Ivo"}]}
    written = after(at, {**write, "text": json.dumps(whole)})
    assert "Ivo" in written


def test_columns_may_go_from_a_table_with_no_rows() -> None:
    at = made(CASES["sheet"]().form, json.dumps({**table("May"), "rows": []}))
    write: JsonObject = {"do": "write", "text": '{"columns": [{"name": "Day"}]}'}
    assert "Who" not in after(at, write)


def test_a_rule_the_deck_has_already_may_stand_beside_a_slide() -> None:
    at = made(CASES["slides"]().form, DECK)
    style = "<style>:root  { --on-accent: #ffffff; }</style>"
    slide = "<section><h1>Thank you</h1></section>"
    said = after(at, {"do": "add", "after": "last", "text": style + slide})
    assert said == after(at, {"do": "add", "after": "last", "text": slide})
    other: JsonObject = {"do": "add", "after": "last"}
    white = style.replace("#ffffff", "#000000") + slide
    assert "Beside a slide" in why_not(at, {**other, "text": white})


def test_slides_with_no_place_go_last() -> None:
    at = made(CASES["slides"]().form, DECK)
    said = after(at, {"do": "add", "text": "<section><h1>Thank you</h1></section>"})
    assert said.rstrip().endswith("<h1>Thank you</h1></section>")


@pytest.mark.parametrize("do", ["remove", "replace"])
def test_a_change_that_says_nothing_holds_no_other_back(do: str) -> None:
    at = letter()
    empty: JsonObject = {"do": do}
    lamp: JsonObject = {"do": "add", "after": "last", "text": "Bring a lamp."}
    forms: Forms = {"document": CASES["document"]().form}
    done = asyncio.run(
        edits_that_fit(forms, at, since(at, at), [empty, lamp], ids_from(900))
    )
    assert isinstance(done, Edited)
    assert len(done.not_made) == 1 and f"Change 1: {do} needs" in done.not_made[0]
    assert len(with_edits(at, done.edits).parts) == len(at.parts) + 1
    assert f"{do} needs" in why_not(at, empty)


def test_a_box_may_be_written_as_its_words_alone() -> None:
    at = steps()
    for part in (id_of(at, "Order comes in"), "b1"):
        text = after(at, {"do": "write", "part": part, "text": "Wrap it: twice"})
        box, other = json.loads(text)["boxes"]
        assert box == {"id": "b1", "text": "Wrap it: twice", "group": "Shop"}
        assert other["text"] == "Courier brings it"


@pytest.mark.parametrize("text", ["b2: Wrap it", "b1 -> b2", "Wrap it\nSend it", "{1}"])
def test_what_may_be_more_than_the_words_of_a_box_is_not_written_in_it(
    text: str,
) -> None:
    said = why_not(steps(), {"do": "write", "part": "b1", "text": text})
    assert "JSON" in said


# --- a piece for the end of a page


@pytest.mark.parametrize("end", ["", "\n</body>\n</html>"])
@pytest.mark.parametrize("place", [{}, {"after": "last"}, {"part": "page"}])
def test_html_that_is_added_to_a_page_stands_at_its_end(
    place: JsonObject, end: str
) -> None:
    case = CASES["page"]()
    top = f"<!doctype html><html><body>\n{case.text}" if end else case.text
    line = '<p id="note">The tip is not in it.</p>'
    said = after(made(case.form, top + end), {"do": "add", **place, "text": line})
    assert said == f"{top}\n{line}{end}"


@pytest.mark.parametrize(
    "text",
    [
        ".note { color: red }",
        "<title>Tips</title><p>None</p>",
        "Tip <b>not</b> in it",
        "<p>Hi</p>\nPut this under the title.",
        "<3 you",
        "<!-- note",
        "<script>let a = 1",
        "<div><p>Hi</p>",
        "<div/>",
        "<p>Hi</p></div>",
        "<b><i>Hi</b></i>",
        "<p>Hi</p><!-- note",
        "</body>",
    ],
)
def test_what_is_no_piece_of_a_page_is_not_added(text: str) -> None:
    case = CASES["page"]()
    at = made(case.form, case.text)
    assert "A page is one part" in why_not(at, {"do": "add", "text": text})
    first = {"do": "add", "after": "first", "text": "<p>Hi</p>"}
    assert "A page is one part" in why_not(at, first)


def test_a_piece_may_hold_a_drawing_and_close_the_page_after_it() -> None:
    case = CASES["page"]()
    piece = '<svg><path d="M0 0"/></svg>\n<hr>\n<script>a < b</script>'
    add: JsonObject = {"do": "add", "text": f"{piece}</body>\n</html>\n"}
    at = made(case.form, case.text)
    assert after(at, add) == f"{case.text}\n{piece}"


@pytest.mark.parametrize("left_open", ["<!-- to do: more", "<script>let a = 1"])
def test_nothing_is_added_where_it_would_not_be_seen(left_open: str) -> None:
    at = made(CASES["page"]().form, f"<p>Hi</p>{left_open}")
    assert "A page is one part" in why_not(at, {"do": "add", "text": "<p>Yes</p>"})


# --- a slide with rules of its own

THANKS = '<section class="thanks"><h1>Thank you</h1></section>'


def test_a_slide_brings_the_rules_for_its_own_class() -> None:
    case = CASES["slides"]()
    at = made(case.form, case.text)
    rules = ".thanks { padding: 90px }\n.thanks h1, h1.thanks { color: var(--accent) }"
    said = after(
        at, {"do": "add", "after": "last", "text": f"<style>{rules}</style>{THANKS}"}
    )
    assert rules in said and said.endswith("Thank you</h1></section>")


@pytest.mark.parametrize(
    "rule",
    [
        "h1 { color: red }",
        ".thanks h1, p { color: red }",
        "section:not(.thanks) { color: red }",
        ".thanks ~ section { color: red }",
        ".split { color: red }",
        ".thanks { h1:not(&) { color: red } }",
        "section[class$='.new'] { color: red }",
        "} .thanks { color: red",
        ".thanks { color: red } h1",
    ],
)
def test_a_rule_that_reaches_the_other_slides_is_not_taken_with_a_slide(
    rule: str,
) -> None:
    case = CASES["slides"]()
    at = made(case.form, case.text)
    text = f"<style>{rule}</style>{THANKS}"
    said = why_not(at, {"do": "add", "after": "last", "text": text})
    assert "only rules for classes that no other slide has" in said
