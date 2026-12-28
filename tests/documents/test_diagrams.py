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
    assert part.words == 'Parcels\nParcel comes in\nIs it "ours"?'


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


def test_a_model_that_writes_mermaid_is_told_of_the_block() -> None:
    at = document("```mermaid\ngraph TD\nA --> B\n```\n\n```python\nx = 1\n```")
    faults = run(FORM.faults(at))
    assert isinstance(faults, tuple)
    (fault,) = faults
    assert fault.startswith(f"The block {part_id(1)} is Mermaid")


def test_a_diagram_goes_by_its_title() -> None:
    at = document(BLOCK)
    assert (FORM.word(at.parts[0]), FORM.label(at, part_id(1))) == (
        "diagram",
        "Parcels",
    )


def test_the_example_a_model_reads_can_be_drawn() -> None:
    _, _, rest = FORM.how_to.partition("```diagram\n")
    (part,) = drafts("```diagram\n" + rest.partition("```")[0] + "```")
    assert "broken" not in part.body
