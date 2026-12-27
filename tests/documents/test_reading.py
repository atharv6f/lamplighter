"""Markdown as the parts of a document, and back."""

import asyncio
import random
from dataclasses import replace

import pytest

from lamplighter.adapters.markdown_documents.runs import plain, saved_runs
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import ArtifactAt, JsonObject, PartDraft, Unreadable, added
from tests.artifact_forms import bare, ids_from, made
from tests.documents.kit import FORM, drafts, kinds, words_of


def only(text: str) -> PartDraft:
    (part,) = drafts(text)
    return part


def test_each_kind_of_part_is_read() -> None:
    text = (
        "## Plan\n\nWe walk.\n\n1. Pack\n2. Go\n\n- [x] Map\n\n> Slow is fine.\n\n"
        "> [!NOTE]\n> Take water.\n\n---\n\n```python\nprint(1)\n```"
    )
    assert kinds(text) == [
        "heading",
        "paragraph",
        "item",
        "item",
        "item",
        "quote",
        "note",
        "rule",
        "code",
    ]


def test_marks_and_links_are_runs() -> None:
    part = only("Bring **bread** and [*soup*](https://soup.example/a) at `noon`.")
    assert part.body["runs"] == [
        {"text": "Bring "},
        {"text": "bread", "bold": True},
        {"text": " and "},
        {"text": "soup", "italic": True, "link": "https://soup.example/a"},
        {"text": " at "},
        {"text": "noon", "code": True},
        {"text": "."},
    ]
    assert part.words == "Bring bread and soup at noon."


@pytest.mark.parametrize(
    "address", ["javascript:alert(1)", "file:///etc/hosts", "data:text/html,x", "/a"]
)
def test_a_link_that_is_no_web_or_mail_address_keeps_only_its_words(
    address: str,
) -> None:
    assert plain(saved_runs(only(f"See [here]({address}).").body["runs"]))
    assert "link" not in str(only(f"See [here]({address}).").body)


def test_html_stays_plain_text() -> None:
    part = only("<b>Hi</b> <script>alert(1)</script>")
    assert part.body["runs"] == [{"text": "<b>Hi</b> <script>alert(1)</script>"}]


def test_an_item_knows_how_deep_it_is_and_its_box() -> None:
    parts = drafts("3. One\n4. Two\n    - [ ] Under\n\n      Still under")
    settings = [part.settings for part in parts]
    assert settings == [
        {"mark": "number", "depth": 0, "start": 3},
        {"mark": "number", "depth": 0},
        {"mark": "box", "depth": 1},
    ]
    assert parts[2].body["done"] is False
    assert parts[2].words == "Under\nStill under"


def test_a_row_longer_than_the_names_loses_no_place() -> None:
    part = only("| Who | What |\n|---|---|\n| Noor | soup | 12 |\n| Ivo |")
    assert words_of(part.body["columns"]) == ["Who", "What", ""]
    rows = part.body["rows"]
    assert isinstance(rows, list)
    assert [words_of(row) for row in rows] == [["Noor", "soup", "12"], ["Ivo", "", ""]]


def test_a_table_in_a_block_of_code_is_left_alone() -> None:
    text = "| a | b |\n|---|---|\n| 1 | 2 | 3 |"
    assert only(f"```\n{text}\n```").body["text"] == text


def test_a_chart_is_read_with_its_numbers() -> None:
    part = only(
        '```chart\ntype: bar\ntitle: Soup\nDay, Cups, Bowls\n"Fri, noon", 3, 4.5\n```'
    )
    assert part.body == {
        "type": "bar",
        "title": "Soup",
        "columns": ["Day", "Cups", "Bowls"],
        "rows": [["Fri, noon", 3, 4.5]],
    }


@pytest.mark.parametrize("names", ["Sat, 120", "Team, 2023, 2024"])
def test_a_chart_whose_first_line_could_be_numbers_is_not_guessed(names: str) -> None:
    part = only(f"```chart\ntype: line\n{names}\nSun, 95\n```")
    assert list(part.body) == ["broken"]


@pytest.mark.parametrize(
    "cell", ["9" * 5_000, "9" * 400 + ".5", "x" * 140_000, '"open']
)
def test_a_chart_a_model_got_stuck_in_is_kept_as_it_was_written(cell: str) -> None:
    block = f"```chart\ntype: bar\nDay, Cups\nSat, {cell}\n```"
    assert list(only(block).body) == ["broken"]


def test_a_whole_answer_in_a_block_is_the_document() -> None:
    parts = made(FORM, "```markdown\n# Plan\n\n- One\n```").parts
    assert [part.kind for part in parts] == ["heading", "item"]


def test_a_document_that_starts_and_ends_with_code_is_no_answer_in_a_block() -> None:
    parts = made(FORM, "```markdown\n# Hi\n```\n\nSo.\n\n```python\n1\n```").parts
    assert [part.kind for part in parts] == ["code", "paragraph", "code"]


def test_the_ids_a_list_was_shown_with_come_off_and_its_depths_stay() -> None:
    at = made(FORM, "- Soup\n    - In a flask\n        - The red one\n\n# Plan")
    shown = asyncio.run(FORM.shown(at, None))
    assert isinstance(shown, str)
    assert [part.settings for part in drafts(shown)] == [p.settings for p in at.parts]
    assert "p-0000" not in str(drafts(shown))


def test_a_list_nested_too_deep_is_refused_and_not_cut_short() -> None:
    def nested(levels: int) -> str:
        lines = [f"{'    ' * level}- L{level}" for level in range(levels)]
        return "\n".join((*lines, "", "End"))

    assert drafts(nested(20))[-1].words == "End"
    assert len(drafts(nested(20))) == 21
    refused = FORM.read(nested(40), ids_from(0))
    assert isinstance(refused, Unreadable) and "levels" in refused.problems[0]


@pytest.mark.parametrize("before", ["```x``` is code.", "~~~\n```\n~~~"])
def test_a_wide_row_is_kept_whatever_code_stands_before(before: str) -> None:
    table = drafts(f"{before}\n\n| a | b |\n|---|---|\n| 1 | 2 | 3 |")[-1]
    assert words_of(table.body["columns"]) == ["a", "b", ""]


def test_a_line_end_at_the_end_or_in_a_heading_is_none() -> None:
    assert [part.words for part in drafts("Hello<br>\n\n# A<br>B\n\n- x<br>")] == [
        "Hello",
        "A B",
        "x",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "1. is not a list here",
        "# not a heading",
        "- not an item",
        "> not a quote",
        "a * b * c and _x_ and `y` and ~~z~~",
        "| a | b |",
        "[x](y) [!NOTE]",
        "--- three",
        "two\nlines",
        "ends with a backslash \\",
        "<br>",
        "&amp; and &",
    ],
)
def test_plain_text_that_looks_like_markdown_stays_plain_text(text: str) -> None:
    body: JsonObject = {"runs": [{"text": text}]}
    at = _document(PartDraft("paragraph", body, text))
    written = FORM.written(at, FORM.scope(at, None))
    assert bare(made(FORM, written)) == bare(at), written


def test_any_document_reads_back_as_it_was_written() -> None:
    draw = random.Random(7)
    for _ in range(300):
        at = made(FORM, _random_text(draw))
        written = FORM.written(at, FORM.scope(at, None))
        assert bare(made(FORM, written)) == bare(at), written


_PIECES = [
    "bread", "**soup**", "*tea*", "`a|b`", "~~old~~", "5 * 3", "a_b_c", "1.", "#1",
    "[link](https://a.example/(x))", "\\", "|", "<i>", "!", "- ", "**a *b* c**", "&lt;",
]  # fmt: skip


def _random_text(draw: random.Random) -> str:
    def line() -> str:
        return " ".join(draw.choices(_PIECES, k=draw.randint(1, 6)))

    def cell() -> str:
        return line().replace("|", "\\|")

    blocks: list[str] = []
    for _ in range(draw.randint(1, 8)):
        kind = draw.randrange(6)
        if kind == 0:
            blocks.append("#" * draw.randint(1, 6) + " " + line())
        elif kind == 1:
            blocks.append(f"{line()}\\\n{line()}")
        elif kind == 2:
            depths = [0]
            for _ in range(draw.randint(0, 5)):
                depths.append(draw.randint(0, depths[-1] + 1))
            marks = ["- ", "1. ", "- [x] ", "- [ ] "]
            blocks.append(
                "\n".join("    " * d + draw.choice(marks) + line() for d in depths)
            )
        elif kind == 3:
            blocks.append(f"> [!NOTE]\n> {line()}\n>\n> {line()}")
        elif kind == 4:
            blocks.append(
                f"| {cell()} | {cell()} |\n|:-:|---|\n"
                f"| {cell()} | {cell()} | {cell()} |"
            )
        else:
            blocks.append(f"````\n{line()}\n```\n{line()}\n````")
    return "\n\n".join(blocks)


def _document(*drafts: PartDraft) -> ArtifactAt:
    empty = replace(made(FORM, "x"), parts=())
    return with_edits(empty, added(drafts, None, "last", ids_from(50)))


@pytest.mark.parametrize(
    "second", ["| What | EUR |\n| --- | ---: |\n", "| --- | --- |\n"]
)
def test_a_table_written_into_a_table_has_its_names_once(second: str) -> None:
    head = "| What | EUR |\n| --- | ---: |\n"
    (table,) = drafts(f"{head}{second}| Rope | 14 |\n| - | -- |")
    rows = table.body["rows"]
    assert isinstance(rows, list)
    assert [words_of(row) for row in rows] == [["Rope", "14"], ["-", "--"]]
