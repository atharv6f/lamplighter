"""A book of JSON lines parses each line once, and a rewritten file again whole."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from lamplighter.adapters.jsonl_book import JsonlBook, RowForm
from lamplighter.ports import Failure


class CountingForm:
    """Rows that are made-up numbers, with each line it parsed kept."""

    def __init__(self) -> None:
        """Start with no line parsed."""
        self.parsed: list[str] = []

    def read(self, text: str) -> int:
        """Parse a line, which is a JSON object with a number `n`."""
        self.parsed.append(text)
        try:
            found = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(text) from error
        if not isinstance(found, dict):
            raise ValueError(text)
        n = cast(dict[str, object], found).get("n")
        if not isinstance(n, int):
            raise ValueError(text)
        return n

    def form(self) -> RowForm[int]:
        """Give the book's form with this reader."""
        return RowForm(
            read=self.read,
            text=lambda n: json.dumps({"n": n}),
            refused=_none_refused,
            unreadable=lambda line: "is not a row",
            source="test",
        )


def _none_refused(rows: Sequence[int], row: int) -> Failure | None:
    del rows, row
    return None


def _book(tmp_path: Path) -> tuple[JsonlBook[int], CountingForm, Path]:
    counting = CountingForm()
    path = tmp_path / "book.jsonl"
    return JsonlBook(path, counting.form()), counting, path


def test_a_line_already_read_is_not_parsed_again(tmp_path: Path) -> None:
    writer, _, _ = _book(tmp_path)
    for n in (1, 2, 3):
        assert writer.append(n) is None
    book, counting, _ = _book(tmp_path)
    assert book.rows() == (1, 2, 3)
    assert book.rows() == (1, 2, 3)
    assert counting.parsed == ['{"n": 1}', '{"n": 2}', '{"n": 3}']


def test_after_a_row_is_added_only_its_line_is_parsed(tmp_path: Path) -> None:
    book, counting, _ = _book(tmp_path)
    assert book.append(1) is None
    assert book.rows() == (1,)
    # Another process adds a row to the same file.
    other, _, _ = _book(tmp_path)
    assert other.append(2) is None
    counting.parsed.clear()
    assert book.rows() == (1, 2)
    assert counting.parsed == ['{"n": 2}']


def test_a_file_rewritten_another_way_is_read_again_whole(tmp_path: Path) -> None:
    book, _, path = _book(tmp_path)
    assert book.append(1) is None
    assert book.append(2) is None
    assert book.rows() == (1, 2)
    path.write_text('{"n": 7}\n{"n": 2}\n{"n": 3}\n')
    assert book.rows() == (7, 2, 3)


def test_a_last_line_with_no_newline_is_read_but_not_kept(tmp_path: Path) -> None:
    book, _, path = _book(tmp_path)
    path.write_text('{"n": 1}\n{"n": 2}')
    assert book.rows() == (1, 2)
    # A row cut short by a kill is left out, and the whole lines stay.
    path.write_text('{"n": 1}\n{"n": 2')
    assert book.rows() == (1,)
    path.write_text('{"n": 1}\n{"n": 2}\n')
    assert book.rows() == (1, 2)


def test_a_bad_line_after_the_kept_ones_names_its_own_number(
    tmp_path: Path,
) -> None:
    book, _, path = _book(tmp_path)
    assert book.append(1) is None
    assert book.append(2) is None
    assert book.rows() == (1, 2)
    with path.open("a") as file:
        file.write("made-up words\n")
    found = book.rows()
    assert isinstance(found, Failure), found
    assert found.message.startswith(f"Line 3 of {path} ")
