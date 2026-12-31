"""Diagrams in a document: read, written, changed and checked."""

import json

import pytest

from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_looks import PLAIN
from lamplighter.ports import ArtifactAt, ArtifactHead, JsonObject, WritePart
from tests.artifact_kit import part_id
from tests.documents.kit import FORM, drafts, whole
from tests.sqlite.helpers import run

BOARD: JsonObject = {
    "way": "right",
    "boxes": [
        {"id": "b1", "text": "Parcel comes in", "group": "Hall"},
        {"id": "b2", "text": 'Is it "ours"?', "shape": "question"},
    ],
    "arrows": [{"from": "b1", "to": "b2", "text": "then"}],
}
BLOCK = f"```diagram\ntitle: Parcels\n{json.dumps(BOARD)}\n```"


def document(text: str) -> ArtifactAt:
    ids = iter(range(1, 100))
    parts = FORM.read(text, lambda: part_id(next(ids)))
    assert isinstance(parts, tuple), parts
    head = ArtifactHead(
        "a-00000000000a", "document", "Post", False, False, 1, "", "", None
    )
    return with_edits(ArtifactAt(head, 1, PLAIN, ()), parts)


def test_a_diagram_is_read_and_can_be_found_by_its_words() -> None:
    (part,) = drafts(BLOCK)
    assert part.kind == "diagram"
    assert part.body == {"title": "Parcels", **BOARD}
    assert part.words == 'Parcels\nParcel comes in\nIs it "ours"?\nHall\nthen'


@pytest.mark.parametrize(
    "block",
    [
        f"Title: Parcels\n{json.dumps(BOARD)}",
        json.dumps({"title": "Parcels", **BOARD}),
        f"title: Parcels\n{json.dumps({'title': 'Parcels', **BOARD})}",
    ],
)
def test_a_title_is_found_wherever_a_model_writes_it(block: str) -> None:
    (part,) = drafts(f"```diagram\n{block}\n```")
    assert part.body == {"title": "Parcels", **BOARD}


@pytest.mark.parametrize(
    ("block", "problem"),
    [
        (
            f"way: right\n{json.dumps(BOARD)}",
            'Only a title line may stand before the JSON, and not "way: right".',
        ),
        (
            f"{json.dumps(BOARD)}\ntitle: Parcels",
            'Only a title line may stand before the JSON, and not "title: Parcels".',
        ),
        (
            f"title: Post\n{json.dumps({'title': 'Parcels', **BOARD})}",
            'It has two titles, "Post" and "Parcels".',
        ),
        # Those are for a whiteboard. Word would show a plain box.
        (
            json.dumps({"boxes": [{"id": "a", "text": "Post", "shape": "oval"}]}),
            'The "shape" of the box a must be one of box, question, note.',
        ),
    ],
)
def test_words_that_would_be_lost_are_kept_and_named(block: str, problem: str) -> None:
    at = document(f"```diagram\n{block}\n```")
    assert at.parts[0].body == {"broken": block}
    faults = run(FORM.faults(at))
    assert isinstance(faults, tuple)
    assert faults[0].endswith(problem)


def test_an_emoji_of_a_family_stays_one() -> None:
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    board = json.dumps({"boxes": [{"id": "a", "text": family}]}, ensure_ascii=False)
    assert drafts(f"```diagram\n{board}\n```")[0].words == family


def test_a_diagram_put_right_beside_another_change_keeps_its_part() -> None:
    at = document("Hello.\n\n```diagram\nno board\n```")
    text = f"Good evening to everybody.\n\n{BLOCK}"
    edits = run(FORM.rewrite(at, FORM.scope(at, None), text, lambda: part_id(50)))
    assert isinstance(edits, tuple)
    written = [each for each in edits if isinstance(each, WritePart)]
    assert part_id(2) in [each.part_id for each in written]


@pytest.mark.parametrize("block", [BLOCK, BLOCK.replace("title: Parcels\n", "")])
def test_what_is_written_reads_back_as_the_same(block: str) -> None:
    at = document(f"# Post\n\n{block}\n\nThe end.")
    assert drafts(whole(at)) == drafts(f"# Post\n\n{block}\n\nThe end.")


def test_a_word_changed_in_a_diagram_keeps_the_part() -> None:
    at = document(f"# Post\n\n{BLOCK}")
    text = whole(at).replace("Parcel comes in", "Letter comes in")
    edits = run(FORM.rewrite(at, FORM.scope(at, None), text, lambda: part_id(50)))
    assert isinstance(edits, tuple)
    (edit,) = edits
    assert isinstance(edit, WritePart)
    assert edit.part_id == part_id(2)


def test_a_diagram_that_can_not_be_drawn_is_kept_and_named() -> None:
    board = (
        '{"boxes": [{"id": "a", "text": "A"}], "arrows": [{"from": "a", "to": "b"}]}'
    )
    broken = f"```diagram\n{board}\n```"
    at = document(f"Hello.\n\n{broken}")
    assert whole(at).endswith(broken)
    assert run(FORM.faults(at)) == (
        f"The diagram {part_id(2)} can't be drawn."
        " An arrow goes from a to b, and there is no box b.",
    )


def test_a_diagram_too_full_to_read_on_a_page_is_named() -> None:
    boxes = [{"id": f"b{number}", "text": "Step"} for number in range(31)]
    full = json.dumps({"boxes": boxes})
    faults = run(FORM.faults(document(f"```diagram\n{full}\n```")))
    assert isinstance(faults, tuple)
    assert faults[0].endswith("A diagram in a document has at most 30 boxes.")
    fits = json.dumps({"boxes": boxes[:30]})
    assert run(FORM.faults(document(f"```diagram\n{fits}\n```"))) == ()
    ways = [{"from": f"b{a}", "to": f"b{b}"} for a in range(9) for b in range(9)]
    many = [each for each in ways if each["from"] != each["to"]][:61]
    crowded = json.dumps({"boxes": boxes[:30], "arrows": many})
    faults = run(FORM.faults(document(f"```diagram\n{crowded}\n```")))
    assert isinstance(faults, tuple)
    assert faults[0].endswith("A diagram in a document has at most 60 arrows.")


def test_a_model_that_writes_mermaid_is_told_of_the_block() -> None:
    at = document("```Mermaid\ngraph TD\nA --> B\n```\n\n```python\nx = 1\n```")
    faults = run(FORM.faults(at))
    assert isinstance(faults, tuple)
    (fault,) = faults
    assert fault.startswith(f"The code block {part_id(1)} is a drawing in Mermaid.")


@pytest.mark.parametrize(
    "drawn",
    [
        "┌─────┐\n│ In  │\n└──┬──┘\n   ▼\n  Out",
        "+----+\n| In |\n+----+",
        "In --> Check --> Out",
        "Parcel comes in\n  ↓\nDamaged?\n  ↓\nSend it back",
        "In -> Check -> Out",
    ],
)
def test_a_drawing_made_of_signs_is_told_how_a_diagram_is_written(drawn: str) -> None:
    faults = run(FORM.faults(document(f"Hello.\n\n```\n{drawn}\n```")))
    assert isinstance(faults, tuple)
    (fault,) = faults
    assert fault.startswith(f"The code block {part_id(2)} is a drawing made of signs.")
    _, _, rest = fault.partition("on the next line ")
    (told,) = drafts(f"```diagram\n{rest.removesuffix(', then ```.')}\n```")
    assert "broken" not in told.body


@pytest.mark.parametrize(
    "block",
    [
        "```\nphotos/\n├── may/\n│   └── boat.jpg\n└── june/\n```",
        "```python\ndef a() -> int: ...\ndef b() -> int: ...\n```",
        "```\nmake check --all\nx = y > 2\n```",
    ],
)
def test_other_code_is_no_drawing(block: str) -> None:
    assert run(FORM.faults(document(block))) == ()


def test_a_diagram_goes_by_its_title() -> None:
    at = document(BLOCK)
    assert (FORM.word(at, at.parts[0]), FORM.label(at, part_id(1))) == (
        "diagram",
        "Parcels",
    )


def test_the_example_a_model_reads_can_be_drawn() -> None:
    _, _, rest = FORM.how_to.partition("```diagram\n")
    (part,) = drafts("```diagram\n" + rest.partition("```")[0] + "```")
    assert "broken" not in part.body
