"""What you type into a document in the app: which parts it changes, and into what."""

import pytest

from lamplighter.adapters.markdown_documents import DocumentTyping
from lamplighter.adapters.markdown_documents.runs import plain, saved_runs
from lamplighter.core.artifact_changes import part_ids
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    ArtifactAt,
    ArtifactPart,
    JsonObject,
    Typed,
    TypedAway,
    TypedPart,
    TypedText,
    TypedTick,
    TypedWords,
    Unreadable,
    artifact_part_id_for,
)
from tests.artifact_forms import DOCUMENT, made
from tests.documents.kit import FORM, id_of, whole

TYPING: TypedText = DocumentTyping()
AT = made(FORM, DOCUMENT)


def words(text: str, **marks: bool | str) -> JsonObject:
    return {"text": text, **marks}


def typed(*pieces: Typed, at: ArtifactAt = AT) -> ArtifactAt | Unreadable:
    """Give the document with the typing saved."""
    ids = part_ids(lambda count: artifact_part_id_for("press", count))
    edits = TYPING.edits(at, pieces, ids)
    return edits if isinstance(edits, Unreadable) else with_edits(at, edits)


def after(*pieces: Typed, at: ArtifactAt = AT) -> str:
    """Give the document's Markdown with the typing saved."""
    found = typed(*pieces, at=at)
    assert isinstance(found, ArtifactAt)
    return whole(found)


def test_words_and_marks_are_kept_as_they_were_typed() -> None:
    runs = (words("Now on "), words("Mondays", bold=True), words(" at 2 * 3"))
    text = after(TypedWords(id_of(AT, "We eat"), runs))
    assert "\n\nNow on **Mondays** at 2 * 3\n\n" in text
    assert text.replace("Now on **Mondays** at 2 * 3", "") == whole(AT).replace(
        "We eat together on **Fridays**, at [the park](https://park.example/lunch).",
        "",
    )


@pytest.mark.parametrize("text", ["# Not a title", "- no item", "1. no number", "> x"])
def test_what_looks_like_markdown_stays_plain_words(text: str) -> None:
    found = typed(TypedWords(id_of(AT, "We eat"), (words(text),)))
    assert isinstance(found, ArtifactAt)
    (part,) = [each for each in found.parts if each.part_id == id_of(AT, "We eat")]
    assert part.kind == "paragraph" and part.body == {"runs": [{"text": text}]}
    # A model that reads the document and writes it again changes nothing.
    assert [p.body for p in made(FORM, whole(found)).parts] == [
        p.body for p in found.parts
    ]


def said(part: ArtifactPart) -> str:
    return plain(saved_runs(part.body["runs"]))


@pytest.mark.parametrize(
    ("runs", "kept"),
    [
        # Markdown has no mark that ends inside a word like these.
        ((words("Note:", bold=True), words("see")), "Note:see"),
        ((words("see"), words("(a)", bold=True)), "see(a)"),
        ((words("a\nb", code=True),), "a b"),
        ((words("\u00a0Eat "),), "Eat"),
    ],
)
def test_words_whose_marks_cannot_be_written_are_kept_without(
    runs: tuple[JsonObject, ...], kept: str
) -> None:
    found = typed(TypedWords(id_of(AT, "We eat"), runs))
    assert isinstance(found, ArtifactAt)
    (part,) = [each for each in found.parts if each.part_id == id_of(AT, "We eat")]
    assert said(part) == kept


def test_a_heading_stays_one_line() -> None:
    found = typed(TypedWords(id_of(AT, "Lunch club"), (words("Lunch\nclub two"),)))
    assert isinstance(found, ArtifactAt)
    assert said(found.parts[0]) == "Lunch club two"


def test_a_box_typed_into_a_list_is_only_words() -> None:
    at = made(FORM, "- Milk")
    found = typed(TypedWords(id_of(at, "Milk"), (words("[x] Milk"),)), at=at)
    assert isinstance(found, ArtifactAt)
    assert "done" not in found.parts[0].body
    assert said(found.parts[0]) == "[x]\u200b Milk"


def test_the_same_words_make_no_edit() -> None:
    runs = (words("Bring "), words("a cup.", bold=False), words(""))
    ids = part_ids(lambda count: artifact_part_id_for("press", count))
    assert TYPING.edits(AT, [TypedWords(id_of(AT, "Bring"), runs)], ids) == ()


def test_only_a_web_or_a_mail_address_stays_a_link() -> None:
    runs = (
        words("one", link="javascript:alert(1)"),
        words(" "),
        words("two", link="mailto:noor@club.example"),
    )
    text = after(TypedWords(id_of(AT, "We eat"), runs))
    assert "\n\none [two](mailto:noor@club.example)\n\n" in text


def test_a_box_is_ticked_with_new_words_or_alone() -> None:
    soup = id_of(AT, "Soup")
    assert "- [x] Soup" in after(TypedTick(soup, done=True))
    both = after(TypedWords(soup, (words("Stew"),)), TypedTick(soup, done=True))
    assert "- [x] Stew" in both
    assert isinstance(typed(TypedTick(id_of(AT, "Bread"), done=True)), Unreadable)


def test_cells_of_a_table_are_written_by_row_and_column() -> None:
    table = id_of(AT, "Who, What")
    text = after(
        TypedWords(table, (words("Cups | mugs"),), (0, 1)),
        TypedWords(table, (words("4"),), (1, 1)),
        TypedWords(table, (), (2, 0)),
    )
    assert "| Who | Cups \\| mugs |\n| --- | --: |\n| Noor | 4 |\n|  | 5 |" in text
    for cell in (None, (3, 0), (0, 2), (-1, 0)):
        assert isinstance(typed(TypedWords(table, (words("x"),), cell)), Unreadable)


def test_a_mark_that_cannot_be_written_leaves_the_other_cells_theirs() -> None:
    at = made(FORM, "| Who |\n| --- |\n| **Noor** |\n| Ivo |")
    cell = TypedWords(
        at.parts[0].part_id, (words("see"), words("(a)", bold=True)), (2, 0)
    )
    assert after(cell, at=at).endswith("| **Noor** |\n| see(a) |")


def test_new_parts_stand_in_the_order_they_come_in() -> None:
    soup = id_of(AT, "Soup")
    text = after(
        TypedPart(soup, (words("Salt"),), like=soup),
        TypedPart(soup, (words("Spoons"),), like=soup),
        TypedPart(None, (words("Before all."),)),
        TypedPart(id_of(AT, "Lunch club"), (words("Under the title."),)),
    )
    assert "- [ ] Soup\n- [ ] Salt\n- [ ] Spoons\n" in text
    assert text.startswith("Before all.\n\n# Lunch club\n\nUnder the title.\n\nWe eat")


def test_a_new_item_is_as_deep_as_the_one_it_is_like_and_has_no_tick() -> None:
    at = made(FORM, "- [x] A\n    1. B")
    text = after(
        TypedPart(id_of(at, "B"), (words("C"),), like=id_of(at, "B")),
        TypedPart(id_of(at, "B"), (words("D"),), like=id_of(at, "A")),
        at=at,
    )
    assert text == "- [x] A\n    1. B\n    2. C\n- [ ] D"


def test_a_list_that_starts_at_three_goes_on_counting() -> None:
    at = made(FORM, "3. A")
    text = after(TypedPart(id_of(at, "A"), (words("B"),), id_of(at, "A")), at=at)
    assert text == "3. A\n4. B"


def test_a_heading_that_is_deleted_leaves_its_section() -> None:
    text = after(TypedAway(id_of(AT, "Who brings what")))
    assert "Who brings what" not in text and "- Bread" in text


def test_typing_in_a_part_that_is_not_there_is_refused() -> None:
    nobody = "p-ffffffffffff"
    for piece in (
        TypedWords(nobody, ()),
        TypedTick(nobody, done=True),
        TypedAway(nobody),
        TypedPart(nobody, (words("x"),)),
        TypedWords(id_of(AT, "People at lunch"), (words("x"),)),
        TypedPart(id_of(AT, "Soup"), ()),
    ):
        assert isinstance(typed(piece), Unreadable), piece
