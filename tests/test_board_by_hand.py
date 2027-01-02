"""What you draw, move, color and take out on a whiteboard by hand becomes edits."""

import asyncio
import json
from itertools import count

import pytest

from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core.artifact_changes import Edited, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    LAST,
    ArtifactAt,
    JsonObject,
    JsonValue,
    NewPartId,
    Place,
    Unreadable,
)
from tests.artifact_kit import part_id
from tests.test_whiteboard_form import Ids, board, but, changed, part

FORM = WhiteboardForm()


def place(x: float, y: float, w: float = 120, h: float = 60) -> dict[str, JsonValue]:
    return {"x": x, "y": y, "w": w, "h": h}


def new_ids(start: int = 1000) -> NewPartId:
    """Give ids that no part of the board has yet."""
    ids = count(start)
    return lambda: part_id(next(ids))


def by_hand(at: ArtifactAt, asked: JsonObject) -> ArtifactAt | str | None:
    """Give the board after this, or why it can't be."""
    edits = FORM.arranged(at, at.parts[0], asked, new_ids())
    if isinstance(edits, Unreadable):
        return edits.problems[0]
    return edits if edits is None else with_edits(at, edits)


def done(at: ArtifactAt, asked: JsonObject) -> ArtifactAt:
    after = by_hand(at, asked)
    assert isinstance(after, ArtifactAt), after
    return after


def written(at: ArtifactAt) -> dict[str, list[dict[str, str]]]:
    return json.loads(FORM.written(at, ()))


def shown(at: ArtifactAt) -> dict[str, list[dict[str, str]]]:
    return json.loads(asyncio.run(FORM.shown(at, None)))


def test_boxes_are_placed_and_colored_and_keep_all_else() -> None:
    at = board()
    pack, label = part(at, "b3"), part(at, "b5")
    looks: JsonObject = {
        pack.part_id: {"at": place(10, 20.04), "color": "sand"},
        label.part_id: {"color": "blue"},
        # A chat took this one out meanwhile.
        "p-ffffffffffff": {"at": place(0, 0)},
    }
    after = done(at, {"boxes": looks})
    assert part(after, "b3").settings == {
        **pack.settings,
        "at": place(10, 20),
        "color": "sand",
    }
    assert part(after, "b5").settings == {**label.settings, "color": "blue"}
    assert FORM.written(after, ()) == FORM.written(at, ())
    assert by_hand(after, {"boxes": looks}) == after


def test_what_you_draw_is_added_where_you_drew_it() -> None:
    at = board()
    new: JsonObject = {
        "boxes": [
            {"id": "b7", "text": "Send it", "shape": "oval", "at": place(400, 0)},
            {"id": "b8", "text": "Tape", "shape": "text", "at": place(0, 400)},
        ],
        "arrows": [{"from": "b5", "to": "b7"}, {"from": "b1", "to": "b2"}],
        "drawings": [{"points": [[0, 0], [5.55, 5]]}],
    }
    after = done(at, {"add": new})
    sent = part(after, "b7")
    assert (sent.settings["shape"], sent.settings["at"]) == ("oval", place(400, 0))
    arrows = [(each["from"], each["to"]) for each in written(after)["arrows"]]
    # The second one is there already.
    assert arrows.count(("b1", "b2")) == 1 and ("b5", "b7") in arrows
    drawing = after.parts[-1]
    assert drawing.kind == "drawing"
    assert drawing.body == {"points": [[0, 0], [5.5, 5]]}
    assert (
        FORM.word(after, drawing) == "drawing"
        and FORM.word(after, part(after, "b8")) == "text"
    )
    assert FORM.label(after, drawing.part_id) == "A drawing"


def test_a_box_you_drew_may_have_no_words() -> None:
    at = board()
    box: JsonObject = {"id": "b7", "text": "", "shape": "oval", "at": place(400, 0)}
    arrow: JsonObject = {"from": "b5", "to": "b7"}
    after = done(at, {"add": {"boxes": [box], "arrows": [arrow]}})
    drawn = part(after, "b7")
    assert drawn.body == {"text": ""}
    assert FORM.label(after, drawn.part_id) == "An empty box"
    assert FORM.label(after, after.parts[-1].part_id) == "Label it to b7"
    # Of a text with no words there is nothing to see.
    unseen: JsonObject = {**box, "shape": "text"}
    assert by_hand(at, {"add": {"boxes": [unseen]}}) == (
        'The box b7 needs a "text" of at most 200 characters.'
    )


def test_a_chat_can_change_a_board_with_an_empty_box_on_it() -> None:
    box: JsonObject = {"id": "b7", "text": "", "at": place(400, 0)}
    drawn = done(board(), {"add": {"boxes": [box]}})
    # All of the board written again, with words for another box.
    wrapped = json.loads(FORM.written(drawn, ()).replace("Pack it", "Wrap it"))
    after = with_edits(drawn, changed(drawn, wrapped))
    assert part(after, "b3").body["text"] == "Wrap it"
    assert part(after, "b7") == part(drawn, "b7")
    # All of it, and one more.
    both = written(drawn)
    both["boxes"].append({"id": "b8", "text": "Send it"})
    end = Place(None, LAST)
    more = asyncio.run(FORM.insert(drawn, end, json.dumps(both), new_ids(2000)))
    assert not isinstance(more, Unreadable), more
    assert part(with_edits(drawn, more), "b7") == part(drawn, "b7")
    # A chat's own new box still needs its words.
    both["boxes"][-1]["text"] = ""
    refused = asyncio.run(FORM.rewrite(drawn, (), json.dumps(both), new_ids(2000)))
    assert isinstance(refused, Unreadable)


def test_a_box_goes_with_its_arrows_and_its_empty_group() -> None:
    at = board()
    gone: list[JsonValue] = [part(at, key).part_id for key in ("b3", "b5")]
    after = done(at, {"remove": gone})
    assert [box["id"] for box in written(after)["boxes"]] == ["b1", "b2", "b4", "b6"]
    kinds = [each.kind for each in after.parts]
    assert (kinds.count("arrow"), kinds.count("group")) == (2, 0)


def test_an_arrow_and_a_drawing_are_taken_out_alone() -> None:
    at = done(board(), {"add": {"drawings": [{"points": [[0, 0], [1, 1]]}]}})
    arrow = next(each for each in at.parts if each.kind == "arrow")
    after = done(at, {"remove": [arrow.part_id, at.parts[-1].part_id]})
    left = {each.part_id for each in at.parts} - {arrow.part_id, at.parts[-1].part_id}
    assert {each.part_id for each in after.parts} == left


def test_boxes_are_grouped_and_taken_out_of_their_group() -> None:
    at = board()
    parts: list[JsonValue] = [part(at, key).part_id for key in ("b1", "b4")]
    after = done(at, {"group": {"name": "Front desk", "boxes": parts}})
    groups = {box["id"]: box.get("group") for box in written(after)["boxes"]}
    assert groups["b1"] == groups["b4"] == "Front desk"
    assert groups["b3"] == "Workshop" and groups["b2"] is None
    again = done(after, {"group": {"name": "", "boxes": parts}})
    assert sorted(map(str, written(again)["boxes"])) == sorted(
        map(str, written(at)["boxes"])
    )
    assert "Front desk" not in [each.name for each in again.parts]


def test_tidying_takes_the_places_away_and_keeps_the_rest() -> None:
    at = board()
    pack = part(at, "b3")
    looks: JsonObject = {pack.part_id: {"at": place(10, 20), "color": "rose"}}
    drawn = done(
        at, {"boxes": looks, "add": {"drawings": [{"points": [[0, 0], [1, 1]]}]}}
    )
    after = done(drawn, {"tidy": True})
    assert part(after, "b3").settings == {**pack.settings, "color": "rose"}
    assert after.parts[-1] == drawn.parts[-1]


def test_a_chat_is_told_what_stands_by_what_and_no_place() -> None:
    at = board()
    assert "near" not in str(shown(at))
    looks: JsonObject = {
        part(at, key).part_id: {"at": place(200 * n, 0)}
        for n, key in enumerate(("b1", "b2", "b3", "b4", "b5"))
    }
    looks[part(at, "b6").part_id] = {"at": place(610, 90)}
    drawn: JsonObject = {"drawings": [{"points": [[0, 80], [40, 90]]}]}
    after = done(at, {"boxes": looks, "add": drawn})
    said = shown(after)
    assert {box["id"]: box["near"] for box in said["boxes"] if "near" in box} == {
        "b6": "b4"
    }
    assert said["drawings"] == [{"part": after.parts[-1].part_id, "near": "b1"}]
    assert "at" not in str(said["boxes"][0]) and "points" not in str(said)
    # Moved by hand, the line stands by another box.
    moved: JsonObject = {after.parts[-1].part_id: {"at": {"x": 800, "y": 0}}}
    assert shown(done(after, {"boxes": moved}))["drawings"][0]["near"] == "b5"


def test_a_board_drawn_by_hand_can_be_copied_as_it_was_read() -> None:
    at = board()
    looks: JsonObject = {
        part(at, "b4").part_id: {"at": place(600, 0)},
        part(at, "b6").part_id: {"at": place(610, 90)},
    }
    drawn: JsonObject = {"drawings": [{"points": [[600, 0], [640, 9]]}]}
    after = done(at, {"boxes": looks, "add": drawn})
    read = asyncio.run(FORM.shown(after, None))
    assert '"near"' in read and '"drawings"' in read and '"groups"' in read
    words = part(after, "b4").body["text"]
    new = read.replace(f'"text": "{words}"', '"text": "Ring them"')
    change: JsonObject = {"do": "replace", "old": read, "new": new}
    edited = asyncio.run(
        edits_for({"whiteboard": FORM}, after, since(after, after), [change], new_ids())
    )
    assert isinstance(edited, Edited), edited
    now = with_edits(after, edited.edits)
    assert part(now, "b4").body["text"] == "Ring them"
    assert now.parts[-1] == after.parts[-1]


def test_a_chat_s_change_leaves_places_colors_and_drawings() -> None:
    at = board()
    looks: JsonObject = {part(at, "b3").part_id: {"at": place(1, 2), "color": "rose"}}
    drawn = done(
        at, {"boxes": looks, "add": {"drawings": [{"points": [[0, 0], [1, 1]]}]}}
    )
    after = with_edits(drawn, changed(drawn, but(b3={"text": "Wrap it"})))
    assert part(after, "b3").settings == part(drawn, "b3").settings
    assert after.parts[-1] == drawn.parts[-1]


def test_a_full_board_and_a_key_that_is_taken_are_refused() -> None:
    at = board()
    many: JsonObject = {
        "boxes": [{"id": f"n{n}", "text": "x", "at": place(0, 0)} for n in range(55)]
    }
    assert by_hand(at, {"add": many}) == "A board has at most 60 boxes."
    twice: JsonObject = {"boxes": [{"id": "b1", "text": "x", "at": place(0, 0)}]}
    assert by_hand(at, {"add": twice}) == (
        "There is a box b1 already. Give a new one an id of its own, such as b7."
    )
    lines: list[JsonValue] = [{"points": [[0, 0], [1, 1]]}] * 201
    assert by_hand(at, {"add": {"drawings": lines}}) == (
        "A board has at most 200 drawings."
    )


B3 = part(board(), "b3").part_id


@pytest.mark.parametrize(
    "asked",
    [
        {},
        {"boxes": []},
        {"boxes": {B3: {"key": "b2"}}},
        {"boxes": {B3: {"color": "red"}}},
        {"boxes": {B3: {"at": {**place(0, 0), "way": "down"}}}},
        {"boxes": {B3: {"at": place(1e9, 0)}}},
        {"boxes": {B3: {"at": place(float("nan"), 0)}}},
        {"boxes": {B3: {"at": place(True, 0)}}},
        {"boxes": {B3: {"at": place(0, 0, w=1)}}},
        {"boxes": {B3: {"at": {"x": 1}}}},
        {"add": {"boxes": ["b9"]}},
        {"add": {"drawings": [{"points": [[0, 0]]}]}},
        {"add": {"drawings": [{"points": [[0, 0], [1, 1, 1]]}]}},
        {"add": {"drawings": [{"points": [[0, 0]] * 1001}]}},
        {"remove": [7]},
        {"remove": "b1"},
        {"group": {"name": "x" * 61, "boxes": []}},
        {"tidy": True, "more": 1},
    ],
)
def test_what_the_app_never_says_changes_nothing(asked: JsonObject) -> None:
    assert by_hand(board(), asked) is None
    assert FORM.arranged(board(), part(board(), "b3"), asked, Ids()) is None
