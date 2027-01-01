"""Whiteboards: what a model writes becomes parts, and a change only what differs."""

import json
from dataclasses import replace
from itertools import count

import pytest

from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactHead,
    ArtifactPart,
    JsonObject,
    MovePart,
    Place,
    ShapePart,
    TakeOutPart,
    Unreadable,
    WritePart,
)
from tests.artifact_kit import ARTIFACT, PLAIN, part_id
from tests.sqlite.helpers import run

FORM = WhiteboardForm()
BOXES: list[dict[str, object]] = [
    {"id": "b1", "text": "Order comes in"},
    {"id": "b2", "text": "In stock?", "shape": "question"},
    {"id": "b3", "text": "Pack it", "group": "Workshop"},
    {"id": "b4", "text": "Ask the maker"},
    {"id": "b5", "text": "Label it", "group": "Workshop"},
    {"id": "b6", "text": "Tape is on the top shelf", "shape": "note"},
]
ARROWS: list[dict[str, object]] = [
    {"from": "b1", "to": "b2"},
    {"from": "b2", "to": "b3", "text": "yes"},
    {"from": "b2", "to": "b4", "text": "no"},
    {"from": "b3", "to": "b5"},
]
ORDER: dict[str, object] = {"way": "right", "boxes": BOXES, "arrows": ARROWS}


class Ids:
    """Gives made-up part ids, counting on."""

    def __init__(self) -> None:
        """Start at 1."""
        self._count = count(1)

    def __call__(self) -> str:
        """Give the next one."""
        return part_id(next(self._count))


def board(value: object = ORDER) -> ArtifactAt:
    """Give a saved board of what a model wrote."""
    parts = FORM.read(json.dumps(value), Ids())
    assert not isinstance(parts, Unreadable)
    head = ArtifactHead(
        ARTIFACT, "whiteboard", "An order", False, False, 1, "t", "t", None
    )
    return with_edits(ArtifactAt(head, 1, PLAIN, ()), parts)


def changed(at: ArtifactAt, value: object) -> tuple[ArtifactEdit, ...]:
    """Give the edits for a board a model gave back, with ids of their own."""
    ids = count(1000)
    scope = FORM.scope(at, None)
    text = json.dumps(value)
    edits = run(FORM.rewrite(at, scope, text, lambda: part_id(next(ids))))
    assert isinstance(edits, tuple)
    return edits


def but(**changes: dict[str, object]) -> dict[str, object]:
    """Give the board with some boxes other than they were, by their ids."""
    new = [{**box, **changes.get(str(box["id"]), {})} for box in BOXES]
    return {**ORDER, "boxes": new}


def part(at: ArtifactAt, key: str) -> ArtifactPart:
    """Give the part of the box with this key."""
    return next(p for p in at.parts if p.settings.get("key") == key)


def test_what_is_written_can_be_read_again() -> None:
    at = board()
    text = FORM.written(at, FORM.scope(at, None))
    again = board(json.loads(text))
    assert [(p.kind, p.name, p.body, p.settings) for p in again.parts] == [
        (p.kind, p.name, p.body, p.settings) for p in at.parts
    ]
    assert json.loads(text)["way"] == "right"
    assert "p-" not in text


def test_the_same_board_again_is_no_change() -> None:
    at = board()
    assert changed(at, ORDER) == ()
    assert changed(at, json.loads(FORM.written(at, ()))) == ()


def test_what_a_chat_reads_names_each_part() -> None:
    at = board()
    shown = json.loads(run(FORM.shown(at, None)))
    named = {
        each["part"] for name in ("boxes", "arrows", "groups") for each in shown[name]
    }
    assert named == {p.part_id for p in at.parts if p.kind != "board"}
    # A model that gives it back as it was, ids and all, changes nothing.
    assert changed(at, shown) == ()


def test_a_change_touches_only_what_differs() -> None:
    at = board()
    edits = changed(at, but(b3={"text": "Pack it well"}))
    text = {"text": "Pack it well"}
    assert edits == (WritePart(part(at, "b3").part_id, 1, text, "Pack it well"),)


def test_a_box_between_two_takes_their_arrow_over() -> None:
    at = board()
    new_box = {"id": "b9", "text": "Lee looks at it"}
    ways = [{"from": "b1", "to": "b9"}, {"from": "b9", "to": "b2"}, *ARROWS[1:]]
    boxes = [BOXES[0], new_box, *BOXES[1:]]
    edits = changed(at, {"way": "right", "boxes": boxes, "arrows": ways})
    new = edits[0]
    assert isinstance(new, AddPart)
    # It stands after the box it was written after.
    assert (new.after, new.settings["key"]) == (part(at, "b1").part_id, "b9")
    kinds = [type(edit) for edit in edits]
    assert kinds == [AddPart, AddPart, AddPart, TakeOutPart]
    text = FORM.written(with_edits(at, edits), ())
    assert [b["id"] for b in json.loads(text)["boxes"]][:3] == ["b1", "b9", "b2"]


def test_a_box_taken_out_goes_after_its_arrows() -> None:
    at = board()
    left = {"way": "right", "boxes": BOXES[:3], "arrows": ARROWS[:2]}
    edits = changed(at, left)
    assert all(isinstance(edit, TakeOutPart) for edit in edits)
    kinds = {p.part_id: p.kind for p in at.parts}
    order = [kinds[edit.part_id] for edit in edits if isinstance(edit, TakeOutPart)]
    assert order == ["arrow", "arrow", "box", "box", "box"]
    assert changed(with_edits(at, edits), left) == ()


def test_a_group_keeps_its_id_under_a_new_name() -> None:
    at = board()
    edits = changed(at, but(b3={"group": "Back room"}, b5={"group": "Back room"}))
    group = next(p for p in at.parts if p.kind == "group")
    assert edits == (
        ShapePart(group.part_id, 1, "Back room", {}),
        WritePart(group.part_id, 1, {}, "Back room"),
    )


def test_a_group_that_is_empty_goes() -> None:
    at = board()
    value = but(b3={"group": ""}, b5={"group": "", "text": "Label"})
    after = with_edits(at, changed(at, value))
    assert not [p for p in after.parts if p.kind == "group"]
    assert part(after, "b3").part_id == part(at, "b3").part_id
    assert part(after, "b5").parent is None
    assert changed(after, value) == ()


def test_a_box_moves_into_a_new_group() -> None:
    at = board()
    value = but(b4={"group": "Outside"})
    edits = changed(at, value)
    assert [type(edit) for edit in edits] == [AddPart, MovePart]
    assert changed(with_edits(at, edits), value) == ()


def test_a_box_keeps_where_you_dragged_it_when_a_chat_changes_it() -> None:
    at = board()
    box = part(at, "b3")
    place = {**box.settings, "at": {"x": 40, "y": 90, "w": 120, "h": 60}}
    at = with_edits(at, [ShapePart(box.part_id, 1, "", place)])
    edited = with_edits(at, changed(at, but(b3={"text": "Pack", "shape": "note"})))
    assert part(edited, "b3").settings == {**place, "shape": "note"}
    (turned,) = changed(at, {**ORDER, "way": "down"})
    assert isinstance(turned, ShapePart) and turned.settings == {"way": "down"}


def asked(at: ArtifactAt, *changes: JsonObject) -> ArtifactAt | str:
    """Give the board after a chat's changes, or why they are refused."""
    ids = count(1000)
    done = run(
        edits_for(
            {"whiteboard": FORM}, at, since(at, at), changes, lambda: part_id(next(ids))
        )
    )
    if isinstance(done, Edited):
        return done.at
    assert isinstance(done, Refused)
    return done.why


def test_a_part_taken_out_leaves_the_others() -> None:
    at = board()
    before = json.loads(FORM.written(at, ()))

    def left(part_id: str) -> dict[str, list[dict[str, str]]]:
        after = asked(at, {"do": "remove", "part": part_id})
        assert isinstance(after, ArtifactAt)
        return json.loads(FORM.written(after, ()))

    now = left(part(at, "b4").part_id)
    assert now["boxes"] == [b for b in before["boxes"] if b["id"] != "b4"]
    assert now["arrows"] == [a for a in before["arrows"] if a["to"] != "b4"]
    arrow = next(p for p in at.parts if p.kind == "arrow")
    now = left(arrow.part_id)
    assert (now["boxes"], now["arrows"]) == (before["boxes"], before["arrows"][1:])
    group = next(p for p in at.parts if p.kind == "group")
    assert {b["id"] for b in left(group.part_id)["boxes"]} == {"b1", "b2", "b4", "b6"}
    root = at.parts[0].part_id
    stays = "That part always stays where it is."
    assert asked(at, {"do": "remove", "part": root}) == stays
    assert asked(at, {"do": "move", "part": root, "after": "last"}) == stays


def test_a_board_written_without_one_box_takes_only_that_out() -> None:
    at = board()
    box = part(at, "b2").part_id
    text = FORM.written(with_edits(at, [TakeOutPart(box, 1)]), ())
    after = asked(at, {"do": "write", "part": box, "text": text})
    assert isinstance(after, ArtifactAt)
    assert {p.part_id for p in at.parts} > {p.part_id for p in after.parts}
    assert FORM.written(after, ()) == text


def test_a_box_is_moved_into_a_group_and_nothing_with_it() -> None:
    at = board()
    move: JsonObject = {"do": "move", "part": part(at, "b4").part_id}
    after = asked(at, {**move, "after": part(at, "b3").part_id})
    assert isinstance(after, ArtifactAt)
    groups = {
        b["id"]: b.get("group") for b in json.loads(FORM.written(after, ()))["boxes"]
    }
    assert groups["b4"] == "Workshop"
    assert [k for k, name in groups.items() if name] == ["b3", "b4", "b5"]
    assert len(after.parts) == len(at.parts)
    # Beside the board's own part is a place too.
    more = {
        "do": "add",
        "after": at.parts[0].part_id,
        "text": json.dumps({"boxes": [{"id": "b9", "text": "New"}]}),
    }
    assert isinstance(asked(at, more), ArtifactAt)


def test_a_second_box_under_one_key_goes_with_the_next_change() -> None:
    at = board()
    twin = AddPart(
        part_id(77),
        "box",
        None,
        "last",
        {"text": "Twin"},
        "Twin",
        settings={"key": "b1"},
    )
    at = with_edits(at, [twin])
    assert "Twin" not in FORM.written(at, ())
    edits = changed(at, but(b1={"text": "An order"}))
    assert TakeOutPart(part_id(77), 1) in edits


def test_an_arrow_whose_box_you_took_out_goes_with_the_next_change() -> None:
    at = board()
    at = with_edits(at, [TakeOutPart(part(at, "b4").part_id, 1)])
    text = json.loads(FORM.written(at, ()))
    assert {"from": "b2", "to": "b4", "text": "no"} not in text["arrows"]
    assert changed(at, text) == ()
    # The box that comes may get the old one's key, and not its arrow.
    text["boxes"].append({"id": "b4", "text": "Something else", "shape": "note"})
    after = json.loads(FORM.written(with_edits(at, changed(at, text)), ()))
    assert after["arrows"] == text["arrows"]


def test_more_is_put_into_a_group_and_may_join_what_is_there() -> None:
    at = board()
    group = next(p for p in at.parts if p.kind == "group")
    more = {
        "boxes": [{"id": "b7", "text": "Weigh it"}],
        "arrows": [{"from": "b5", "to": "b7"}],
    }
    ids = count(1000)
    place = Place(group.part_id, "last")

    def insert(value: object) -> tuple[ArtifactEdit, ...] | Unreadable:
        text = json.dumps(value)
        return run(FORM.insert(at, place, text, lambda: part_id(next(ids))))

    edits = insert(more)
    assert isinstance(edits, tuple)
    after = with_edits(at, edits)
    assert part(after, "b7").parent == group.part_id
    assert len(after.parts) == len(at.parts) + 2
    assert insert({"boxes": [{"id": "b1", "text": "Again"}]}) == Unreadable(
        ("There is a box b1 already. Give a new one an id of its own, such as b7.",)
    )
    assert insert({}) == Unreadable(("Give the boxes or arrows to add.",))
    many = [{"id": f"n{number}", "text": "More"} for number in range(60)]
    assert insert({"boxes": many}) == Unreadable(("A board has at most 60 boxes.",))
    assert insert({"arrows": [{"from": "b1", "to": "b2"}]}) == Unreadable(
        ("There is an arrow from b1 to b2.",)
    )


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("no board", "Write one JSON object"),
        ("[" * 100_000 + "{}", None),
        ('{"a": ' + "[" * 100_000 + "}", "Write one JSON object"),
        ('{"boxes": []}', "at least one box"),
        ('{"boxes": "b1"}', '"boxes" must be a list'),
        ('{"boxes": ["b1"]}', 'Each of "boxes" must be an object'),
        ('{"boxes": [{"text": "A"}]}', 'needs an "id"'),
        ('{"boxes": [{"id": "b1"}]}', 'needs a "text"'),
        ('{"boxes": [{"id": "b1", "text": ["A"]}]}', 'needs a "text"'),
        ('{"boxes": [{"id": "b1", "text": "A", "shape": "star"}]}', '"shape"'),
        ('{"boxes": [{"id": "b1", "text": "A", "shape": ["box"]}]}', '"shape"'),
        ('{"boxes": [{"id": "b1", "text": "A", "group": 4}]}', '"group"'),
        ('{"way": "up", "boxes": [{"id": "b1", "text": "A"}]}', '"way"'),
        ('{"way": ["up"], "boxes": [{"id": "b1", "text": "A"}]}', '"way"'),
        (json.dumps({"boxes": [{"id": "b1", "text": "A"}] * 2}), "two boxes"),
        (json.dumps({"boxes": [{"id": "b1", "text": "A" * 201}]}), "at most 200"),
        (json.dumps({"boxes": [{}] * 61}), "at most 60 boxes"),
    ],
)
def test_what_cannot_be_read_says_why(text: str, problem: str | None) -> None:
    found = FORM.read(text, Ids())
    assert isinstance(found, Unreadable)
    assert problem is None or problem in found.problems[0]


@pytest.mark.parametrize(
    ("arrows", "problem"),
    [
        ([{"from": "b1"}], 'needs "from" and "to"'),
        ([{"from": "b1", "to": "b7"}], "there is no box b7"),
        ([{"from": "b1", "to": "b1"}], "to itself"),
        ([{"from": "b1", "to": "b2"}] * 2, "two arrows from b1 to b2"),
        ([{"from": "b1", "to": "b2", "text": "x" * 61}], "at most 60"),
    ],
)
def test_an_arrow_that_cannot_be_drawn_says_why(arrows: object, problem: str) -> None:
    boxes = [
        {"id": "b1", "text": "A"},
        {"id": 2, "text": "B"},
        {"id": "b2", "text": "C"},
    ]
    found = FORM.read(json.dumps({"boxes": boxes, "arrows": arrows}), Ids())
    assert isinstance(found, Unreadable)
    assert problem in found.problems[0]


def test_a_fence_and_loose_spaces_are_no_fault() -> None:
    text = '```json\n{"boxes": [{"id": 1, "text": " Pack\\n it\\u202e "}]}\n```'
    parts = FORM.read(text, Ids())
    assert not isinstance(parts, Unreadable)
    assert parts[1].body == {"text": "Pack it"}
    assert parts[1].settings["key"] == "1"


def test_faults_name_a_box_left_alone_and_an_answer_not_given() -> None:
    at = board()
    assert run(FORM.faults(at)) == ()
    boxes = [
        {"id": "b1", "text": "Ready?", "shape": "question"},
        {"id": "b2", "text": "Go"},
        {"id": "b3", "text": "Alone"},
    ]
    wrong = board({"boxes": boxes, "arrows": [{"from": "b1", "to": "b2"}]})
    answer, alone = run(FORM.faults(wrong))
    assert "doesn't say its answer" in answer
    assert next(p.part_id for p in wrong.parts if p.kind == "arrow") in answer
    assert part(wrong, "b3").part_id in alone
    # After the next save it has stood alone for a while, and is so on purpose.
    later = replace(wrong, version=wrong.version + 1)
    assert run(FORM.faults(later)) == (answer,)


def test_words_with_no_box_may_stand_alone() -> None:
    boxes = [
        {"id": "b1", "text": "Pack"},
        {"id": "b2", "text": "Send"},
        {"id": "b3", "text": "Orders", "shape": "text"},
    ]
    at = board({"boxes": boxes, "arrows": [{"from": "b1", "to": "b2"}]})
    assert run(FORM.faults(at)) == ()


def test_each_part_has_a_word_and_a_label() -> None:
    at = board()
    said = {(FORM.word(at, p), FORM.label(at, p.part_id)) for p in at.parts}
    assert {
        ("whiteboard", "An order"),
        ("group", "Workshop"),
        ("box", "Pack it"),
        ("note", "Tape is on the top shelf"),
        ("arrow", "Pack it to Label it"),
    } <= said


def test_a_change_on_one_box_may_touch_the_whole_board() -> None:
    at = board()
    assert FORM.scope(at, part(at, "b1").part_id) == FORM.scope(at, None)
    assert FORM.scope(at, part_id(999)) == ()


def typed(at: ArtifactAt, on: str, words: object) -> ArtifactAt | str:
    """Give the board once you typed these words on a part, or why it can't be."""
    settings = json.dumps({"text": words})
    return asked(at, {"do": "arrange", "part": on, "settings": settings})


def first(at: ArtifactAt, kind: str) -> ArtifactPart:
    """Give the first part of a kind."""
    return next(p for p in at.parts if p.kind == kind)


def test_words_you_type_in_a_box_change_only_those() -> None:
    at = board()
    box = part(at, "b3")
    after = typed(at, box.part_id, "  Pack it\n well \x07")
    assert isinstance(after, ArtifactAt)
    now = part(after, "b3")
    assert (now.body, now.settings) == ({"text": "Pack it well"}, box.settings)
    others = [p for p in after.parts if p.part_id != box.part_id]
    assert others == [p for p in at.parts if p.part_id != box.part_id]
    # A model reads them too, and the same words again are no change.
    assert "Pack it well" in FORM.written(after, ())
    assert FORM.arranged(after, now, {"text": "Pack it well"}, Ids()) == ()


def test_words_you_type_on_an_arrow_or_a_group_are_kept() -> None:
    at = board()
    for words in ("then", ""):
        after = typed(at, first(at, "arrow").part_id, words)
        assert isinstance(after, ArtifactAt)
        assert first(after, "arrow").body == {"text": words}
    group = first(at, "group")
    after = typed(at, group.part_id, "The back room")
    assert isinstance(after, ArtifactAt)
    boxes = json.loads(FORM.written(after, ()))["boxes"]
    assert {b["id"] for b in boxes if b.get("group") == "The back room"} == {"b3", "b5"}
    edits = FORM.arranged(at, group, {"text": "The back room"}, Ids())
    assert isinstance(edits, tuple)
    # A search finds it by its new name.
    assert [e.words for e in edits if isinstance(e, WritePart)] == ["The back room"]
    assert FORM.arranged(at, group, {"text": "Workshop"}, Ids()) == ()


def test_words_that_cannot_stand_there_say_why() -> None:
    at = board({**ORDER, "boxes": [{**BOXES[0], "group": "Shop"}, *BOXES[1:]]})
    box, arrow = part(at, "b1").part_id, first(at, "arrow").part_id
    group = next(p.part_id for p in at.parts if p.name == "Workshop")
    assert typed(at, box, "x" * 201) == "There is room for 200 characters here."
    assert typed(at, arrow, "x" * 61) == "There is room for 60 characters here."
    assert typed(at, group, "x" * 61) == "There is room for 60 characters here."
    assert typed(at, box, " \n") == typed(at, group, "") == "This can't be empty."
    assert typed(at, group, "Shop") == "Another group is called Shop already."
    never = "That part can't be laid out so."
    assert typed(at, at.parts[0].part_id, "Up") == never
    assert typed(at, box, None) == typed(at, box, 7) == never
    both: JsonObject = {"text": "a", "at": {}}
    assert FORM.arranged(at, part(at, "b1"), both, Ids()) is None
