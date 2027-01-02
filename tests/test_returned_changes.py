"""What was changed in a Word file of a document, once it comes back.

Each file is a real one: written as a document goes out, changed the way a person
changes it in Word, and read as any file from outside is.
"""

import asyncio
import io
from collections.abc import Callable
from dataclasses import replace
from itertools import count
from typing import Any

import docx
from docx.document import Document

from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.word_documents import WordDocuments
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_looks import PLAIN
from lamplighter.core.returned_changes import (
    FilePart,
    Returned,
    returned_changes,
    taken_in,
    words_of,
)
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    Failure,
    PartDraft,
    ReadWordFile,
)
from lamplighter.ports.artifact_form import Unreadable

FORM = MarkdownDocuments()
TEXT = """# Spring trip

We leave on Friday at six in the morning.

Bring a coat, since the evenings are cold.

## What to pack

- a tent
- a stove
- two cups

| Who | What |
| --- | --- |
| Mira | bread |
| Jo | cheese |

> The lake is closed until May.

We come home on Sunday."""


def _document(text: str) -> ArtifactAt:
    ids = count(1)
    edits = FORM.read(text, lambda: f"p-{next(ids):012x}")
    assert not isinstance(edits, Unreadable)
    head = ArtifactHead(
        artifact_id="a-00000000000a",
        type="document",
        title="Spring trip",
        kept_here=False,
        outside=False,
        version=1,
        made_at="",
        changed_at="",
        deleted_at=None,
    )
    return with_edits(ArtifactAt(head, 1, PLAIN, ()), edits)


def _read(data: bytes) -> ReadWordFile:
    found = asyncio.run(DocxReader([]).read(data))
    assert isinstance(found, ReadWordFile)
    return found


def _sent(at: ArtifactAt) -> bytes:
    data = asyncio.run(WordDocuments().write(at, {}))
    assert not isinstance(data, Failure)
    return data


def _went(at: ArtifactAt) -> list[FilePart]:
    found = _read(_sent(at))
    return [*map(FilePart, found.parts, found.part_ids)]


def _changed(data: bytes, change: Callable[[Document], Any]) -> bytes:
    file = docx.Document(io.BytesIO(data))
    change(file)
    out = io.BytesIO()
    file.save(out)
    return out.getvalue()


def _back(
    change: Callable[[Document], Any],
    *,
    marked: bool = True,
    text: str = TEXT,
    now: ArtifactAt | None = None,
) -> Returned:
    at = _document(text)
    found = _read(_changed(_sent(at), change))
    ids = found.part_ids if marked else (None,) * len(found.parts)
    came = [*zip(found.parts, ids, strict=True)]
    return returned_changes(_went(at), came, at, now or at)


def _told(returned: Returned) -> list[tuple[str, str, str]]:
    return [(each.sort, each.old, each.new) for each in returned.changes]


def _paragraph(file: Document, start: str) -> Any:
    return next(each for each in file.paragraphs if each.text.startswith(start))


def _say(start: str, words: str) -> Callable[[Document], None]:
    def change(file: Document) -> None:
        paragraph = _paragraph(file, start)
        paragraph.runs[0].text = words
        for run in paragraph.runs[1:]:
            run.text = ""

    return change


def _in_turn(*changes: Callable[[Document], None]) -> Callable[[Document], None]:
    def change(file: Document) -> None:
        for each in changes:
            each(file)

    return change


def _take_out(start: str) -> Callable[[Document], None]:
    def change(file: Document) -> None:
        element = _paragraph(file, start)._element
        element.getparent().remove(element)

    return change


def _add_before(start: str, words: str) -> Callable[[Document], None]:
    return lambda file: _paragraph(file, start).insert_paragraph_before(words)


def _move_before(start: str, moved: str) -> Callable[[Document], None]:
    def change(file: Document) -> None:
        _paragraph(file, start)._element.addprevious(_paragraph(file, moved)._element)

    return change


def _words(at: ArtifactAt) -> str:
    return FORM.written(at, FORM.scope(at, None))


def _with(returned: Returned, at: ArtifactAt, *chosen: str) -> str:
    ids = count(100)
    picked = frozenset(chosen or (each.change_id for each in returned.changes))
    taken = taken_in(returned, picked, at, lambda: f"p-{next(ids):012x}")
    return _words(with_edits(at, taken.edits))


def test_a_file_that_comes_back_as_it_went_has_no_changes() -> None:
    assert _back(lambda file: None).changes == ()
    assert _back(lambda file: None, marked=False).changes == ()


SIX = _in_turn(
    _say("We leave on", "We leave on Friday at seven in the morning."),
    _add_before("What to pack", "Take the train if you can."),
    _take_out("a stove"),
    _move_before("Bring a coat", "We come home"),
    lambda file: setattr(file.tables[0].cell(2, 1), "text", "apples"),
    _say("What to pack", "What to bring"),
)
SIX_TOLD = [
    (
        "changed",
        "We leave on Friday at six in the morning.",
        "We leave on Friday at seven in the morning.",
    ),
    ("moved", "", "We come home on Sunday."),
    ("added", "", "Take the train if you can."),
    ("changed", "What to pack", "What to bring"),
    ("changed", "Jo | cheese", "Jo | apples"),
    ("removed", "a stove", ""),
]


def test_each_of_six_changes_is_found_and_nothing_else() -> None:
    assert _told(_back(SIX)) == SIX_TOLD


def test_the_words_alone_find_them_when_an_app_loses_the_bookmarks() -> None:
    assert _told(_back(SIX, marked=False)) == SIX_TOLD


def test_taking_all_in_makes_the_document_say_what_the_file_says() -> None:
    at = _document(TEXT)
    assert _with(_back(SIX), at) == (
        TEXT.replace("at six", "at seven")
        .replace("\n\nWe come home on Sunday.", "")
        .replace("Bring a coat", "We come home on Sunday.\n\nBring a coat")
        .replace("## What to pack", "Take the train if you can.\n\n## What to bring")
        .replace("- a stove\n", "")
        .replace("cheese", "apples")
    )


def test_only_the_changes_you_chose_are_taken_in() -> None:
    at, back = _document(TEXT), _back(SIX)
    removed = next(each for each in back.changes if each.sort == "removed")
    assert _with(back, at, removed.change_id) == TEXT.replace("- a stove\n", "")
    added = next(each for each in back.changes if each.sort == "added")
    assert _with(back, at, added.change_id) == TEXT.replace(
        "## What", "Take the train if you can.\n\n## What"
    )


def test_a_part_written_all_anew_is_known_by_its_bookmark() -> None:
    change = _say("Bring a coat", "Nights get chilly up there.")
    told = [
        (
            "changed",
            "Bring a coat, since the evenings are cold.",
            "Nights get chilly up there.",
        )
    ]
    assert _told(_back(change)) == told
    without = _told(_back(change, marked=False))
    assert [sort for sort, *_ in without] == ["added", "removed"]


def test_of_two_parts_that_say_the_same_the_bookmark_says_which_went() -> None:
    text = "First day\n\nWe rest.\n\nSecond day\n\nWe rest.\n\nThird day"
    at = _document(text)
    back = _back(_take_out("We rest."), text=text)
    (gone,) = back.changes
    assert (gone.sort, gone.part_id) == ("removed", at.parts[1].part_id)


def test_marks_on_words_are_a_change_and_an_apps_own_style_is_none() -> None:
    def bold(file: Document) -> None:
        _paragraph(file, "We come home").runs[0].bold = True

    assert [each.sort for each in _back(bold).changes] == ["changed"]

    def as_pages_does(file: Document) -> None:
        # It calls "Normal" "Body", knows no style of ours, and says on the words
        # of a heading what its style says.
        file.styles["Normal"].name = "Body"
        _paragraph(file, "The lake").style = file.styles["Body"]
        _paragraph(file, "What to pack").runs[0].bold = True

    assert _back(as_pages_does).changes == ()


def test_a_heading_made_a_plain_paragraph_takes_the_place_of_the_old_one() -> None:
    def plain(file: Document) -> None:
        _paragraph(file, "What to pack").style = file.styles["Normal"]

    back = _back(plain)
    assert _told(back) == [("changed", "What to pack", "What to pack")]
    assert _with(back, _document(TEXT)) == TEXT.replace("## What", "What")


def _here(old: str, new: str) -> ArtifactAt:
    """Give the document with a word changed here, each part with its id."""
    at = _document(TEXT)
    parts = [
        replace(part, body={"runs": [{"text": words_of(part).replace(old, new)}]})
        if part.kind == "paragraph"
        else part
        for part in at.parts
    ]
    return replace(at, version=2, parts=tuple(parts))


def test_a_part_changed_on_both_sides_says_so_and_keeps_yours_until_you_choose() -> (
    None
):
    here = _here("at six", "at noon")
    back = _back(_say("We leave on", "We leave on Friday at seven."), now=here)
    (change,) = back.changes
    assert change.both
    assert change.old == "We leave on Friday at noon in the morning."
    assert _with(back, here, "none") == _words(here)
    assert "We leave on Friday at seven." in _with(back, here)
    # A change here alone is none that came back.
    assert _back(lambda file: None, now=here).changes == ()


def test_the_same_change_on_both_sides_is_no_change() -> None:
    here = _here("at six", "at seven")
    change = _say("We leave on", "We leave on Friday at seven in the morning.")
    assert _back(change, now=here).changes == ()


def test_words_written_on_a_part_that_is_gone_here_come_as_new() -> None:
    at = _document(TEXT)
    here = replace(at, parts=tuple(p for p in at.parts if p is not at.parts[1]))
    back = _back(_say("We leave on", "We leave on Friday at seven."), now=here)
    (change,) = back.changes
    assert (change.sort, change.both) == ("added", True)
    assert _with(back, here).startswith("# Spring trip\n\nWe leave on Friday at seven.")


def test_a_chart_stays_and_only_its_title_is_told_of() -> None:
    chart = "```chart\ntype: bar\ntitle: Trips\nMonth, Trips\nMay, 3\n```"
    text = f"Before.\n\n{chart}\n\nAfter."
    at = _document(text)
    assert at.parts[1].kind == "chart"
    assert "broken" not in at.parts[1].body
    back = _back(_say("Trips", "Our trips"), text=text)
    assert (back.changes, back.shown_only) == ((), True)
    more = _back(_add_before("After", "Between."), text=text)
    assert not more.shown_only
    assert _with(more, at) == _words(at).replace("After.", "Between.\n\nAfter.")


def test_what_you_left_out_is_not_told_again() -> None:
    at = _document(TEXT)
    data = _changed(_sent(at), SIX)
    found = _read(data)
    came = [*zip(found.parts, found.part_ids, strict=True)]
    back = returned_changes(_went(at), came, at, at)
    ids = count(100)
    left = taken_in(back, frozenset(), at, lambda: f"p-{next(ids):012x}")
    assert left.edits == ()
    assert returned_changes(left.parts, came, at, at).changes == ()
    # And one that comes after it is.
    more = _read(_changed(data, _say("two cups", "three cups")))
    again = [*zip(more.parts, more.part_ids, strict=True)]
    assert _told(returned_changes(left.parts, again, at, at)) == [
        ("changed", "two cups", "three cups")
    ]


def test_a_long_file_written_all_anew_is_compared_in_a_moment() -> None:
    said = [
        PartDraft(
            "paragraph",
            {"runs": [{"text": f"the {n} and the {n * 7}"}]},
            f"the {n} and the {n * 7}",
        )
        for n in range(8_000)
    ]
    went = [FilePart(each, None) for each in said]
    at = replace(_document("One."), parts=())
    came = [
        (replace(each, words=each.words + " more of the same"), None) for each in said
    ]
    start = asyncio.new_event_loop().time()
    returned_changes(went, came, at, at)
    assert asyncio.new_event_loop().time() - start < 10
