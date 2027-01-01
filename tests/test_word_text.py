"""A Word file as the text a document is written as, read back as parts."""

import asyncio
import time
from dataclasses import replace
from itertools import count

import pytest

from lamplighter.adapters import FakeWordReader, WordDocuments
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core.word_text import WordText, word_text
from lamplighter.ports import (
    AddPart,
    Failure,
    JsonObject,
    JsonValue,
    PartDraft,
    ReadWordFile,
    Unreadable,
)
from tests.contract.test_document_writer import document

DOCUMENTS = MarkdownDocuments()
WHOLE = """# Boat trip

Take the **red** boat, *not* the ~~blue~~ one. See [the map](https://example.com/map).

## What to bring

- Rope
    - A long one
    1. Wash it
    2. Dry it
- Oars

3. Push off
4. Row

Sing.

- [ ] Book it
- [x] Pay

| Day | Boats |
| --- | --: |
| Sat | 1,200 |
| Sun | 95 |

> [!NOTE]
> Mind the step.

> The sea is wide.

```
a = 1
b = 2
```

---

The end."""


class OfParts:
    """A reader that gives these parts for any file."""

    def __init__(self, *parts: PartDraft) -> None:
        self.found = ReadWordFile(parts, (None,) * len(parts))

    async def read(self, data: bytes) -> ReadWordFile | Failure:
        return self.found


def paragraph(*runs: JsonObject, kind: str = "paragraph") -> PartDraft:
    return PartDraft(kind, {"runs": [*runs]}, "".join(str(r["text"]) for r in runs))


def text_of(*parts: PartDraft) -> str:
    found = asyncio.run(word_text(OfParts(*parts), DOCUMENTS, b""))
    assert isinstance(found, WordText)
    return found.text


def read_back(text: str) -> tuple[AddPart, ...]:
    ids = count(1)
    parts = DOCUMENTS.read(text, lambda: f"p-{next(ids):012x}")
    assert not isinstance(parts, Unreadable), parts
    return parts


def test_the_word_file_of_a_document_makes_the_same_document() -> None:
    data = asyncio.run(WordDocuments().write(document(WHOLE), {}))
    assert isinstance(data, bytes)
    found = asyncio.run(word_text(DocxReader(()), DOCUMENTS, data))
    assert isinstance(found, WordText), found
    assert found.left_out == ()
    assert read_back(found.text) == read_back(WHOLE)


def test_signs_in_the_words_of_a_file_stay_signs() -> None:
    lines = ("# no heading", "1. no list", "*no mark*", "| no | table |", "[x] no box")
    parts = read_back(text_of(*(paragraph({"text": line}) for line in lines)))
    assert [(part.kind, part.words) for part in parts] == [
        ("paragraph", line) for line in lines
    ]


@pytest.mark.parametrize("kind", ["paragraph", "note", "quote"])
def test_a_mark_that_can_not_be_written_goes_and_its_words_stay(kind: str) -> None:
    runs: list[JsonObject] = [{"text": "Rope:", "bold": True}, {"text": "two of them"}]
    (part,) = read_back(text_of(paragraph(*runs, kind=kind)))
    assert (part.kind, part.words) == (kind, "Rope:two of them")


def test_a_mark_that_can_not_be_written_in_a_table_goes_in_its_place_alone() -> None:
    broken = [{"text": "Rope:", "bold": True}, {"text": "two"}]
    fine = [{"text": "red", "bold": True}]
    body: JsonObject = {"columns": [[{"text": "a"}], []], "rows": [[broken, fine]]}
    table = PartDraft("table", body, "", settings={"align": ["", ""]})
    (part,) = read_back(text_of(table))
    assert part.body["rows"] == [[[{"text": "Rope:two"}], fine]]


@pytest.mark.parametrize("text", ["\\|&", "a|b", "|", "\\\\|", "a\nb|", "`|"])
@pytest.mark.parametrize("mark", ["code", "bold"])
def test_the_words_of_a_place_in_a_table_are_never_changed(
    text: str, mark: str
) -> None:
    cell: list[JsonValue] = [{"text": text, mark: True}]
    body: JsonObject = {"columns": [[{"text": "*a"}]], "rows": [[cell]]}
    (part,) = read_back(text_of(PartDraft("table", body, "", settings={"align": [""]})))
    assert part.words == f"*a\n{text}"


def test_a_long_row_of_spaces_takes_no_time() -> None:
    text = "a" + " " * 49_000 + "b"
    parts = [paragraph({"text": text}), paragraph({"text": text}, kind="heading")]
    parts[1] = replace(parts[1], settings={"level": 1})
    started = time.monotonic()
    assert [part.words for part in read_back(text_of(*parts))] == [text, text]
    # The patterns this once went through took two seconds for each part.
    assert time.monotonic() - started < 1


def test_a_long_file_is_read_in_seconds() -> None:
    parts = [paragraph({"text": f"Line *{at}* of it."}) for at in range(5_000)]
    text = asyncio.run(asyncio.wait_for(_text(parts), 20))
    assert len(read_back(text)) == 5_000


async def _text(parts: list[PartDraft]) -> str:
    found = await word_text(OfParts(*parts), DOCUMENTS, b"")
    assert isinstance(found, WordText)
    return found.text


def test_why_a_file_can_not_be_read_is_passed_on() -> None:
    found = asyncio.run(word_text(FakeWordReader(), DOCUMENTS, b"junk"))
    assert isinstance(found, Failure) and found.kind == "invalid_input"
