"""A document's parts keep their ids when a model writes them anew."""

import asyncio
import time

import pytest

from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    MovePart,
    Place,
    ShapePart,
    TakeOutPart,
    Unreadable,
    WritePart,
)
from tests.artifact_forms import ids_from, made
from tests.documents.kit import FORM, id_of, whole

PLAN = """\
# Picnic

We meet at noon by the lake.

## Food

Everyone brings one thing to share with the others.

- Bread
- Soup
    - In a flask
- Cake

## Rain

We go to the hall when it rains."""


def rewritten(at: ArtifactAt, part: str | None, text: str) -> ArtifactAt:
    edits = asyncio.run(FORM.rewrite(at, FORM.scope(at, part), text, ids_from(1000)))
    assert isinstance(edits, tuple)
    return with_edits(at, edits)


def labels(at: ArtifactAt, scope: tuple[str, ...]) -> list[str]:
    return [FORM.label(at, each) for each in scope]


def test_a_heading_stands_for_its_section_and_the_title_for_itself() -> None:
    at = made(FORM, PLAN)
    assert labels(at, FORM.scope(at, id_of(at, "Food"))) == [
        "Food",
        "Everyone brings one thing to share with the others.",
        "Bread",
        "Soup",
        "In a flask",
        "Cake",
    ]
    assert labels(at, FORM.scope(at, id_of(at, "Picnic"))) == ["Picnic"]
    assert labels(at, FORM.scope(at, id_of(at, "Soup"))) == ["Soup", "In a flask"]


def test_a_section_written_anew_keeps_the_ids_of_what_it_still_says() -> None:
    at = made(FORM, PLAN)
    text = (
        "## Food\n\nEveryone brings one thing to share with all the others.\n\n"
        "- Cups\n- Bread\n- Soup\n    - In a flask"
    )
    after = rewritten(at, id_of(at, "Food"), text)
    assert whole(after) == PLAN.replace(
        "with the others.\n\n- Bread\n- Soup\n    - In a flask\n- Cake",
        "with all the others.\n\n- Cups\n- Bread\n- Soup\n    - In a flask",
    )
    for words in ("Food", "Everyone brings", "Bread", "Soup", "In a flask", "Rain"):
        assert id_of(after, words) == id_of(at, words)
    assert id_of(after, "Cups") not in {part.part_id for part in at.parts}


def test_a_part_that_only_moved_is_moved_and_not_written_again() -> None:
    at = made(FORM, "One\n\nTwo\n\nThree")
    edits = asyncio.run(
        FORM.rewrite(at, FORM.scope(at, None), "Three\n\nOne\n\nTwo", ids_from(9))
    )
    assert edits == (MovePart(id_of(at, "Three"), 1, None, "first"),)


def test_text_with_nothing_in_common_is_a_new_part() -> None:
    at = made(FORM, "We eat bread on Fridays.\n\nNobody has to pay for soup.")
    text = "The hall opens early now.\n\nA key hangs by its back door."
    edits = asyncio.run(FORM.rewrite(at, FORM.scope(at, None), text, ids_from(9)))
    assert isinstance(edits, tuple)
    assert [type(edit) for edit in edits] == [TakeOutPart] * 2 + [AddPart] * 2


def test_one_part_written_anew_is_still_that_part() -> None:
    at = made(FORM, PLAN)
    part = id_of(at, "We go")
    after = rewritten(at, part, "Nobody minds getting wet.")
    assert id_of(after, "Nobody") == part


@pytest.mark.parametrize("text", ["- Hot soup", "Hot soup"])
def test_an_item_under_another_stays_as_deep_as_it_was(text: str) -> None:
    at = made(FORM, PLAN)
    after = rewritten(at, id_of(at, "In a flask"), text)
    assert "- Soup\n    - Hot soup\n- Cake" in whole(after)
    assert id_of(after, "Hot soup") == id_of(at, "In a flask")


def test_a_box_stays_ticked_when_its_words_change() -> None:
    at = made(FORM, "- [x] Book the hall")
    after = rewritten(at, id_of(at, "Book"), "Book the big hall")
    assert whole(after) == "- [x] Book the big hall"


def test_a_ticked_box_is_a_change_of_contents_and_a_new_mark_of_layout() -> None:
    at = made(FORM, "- [ ] Book the hall")
    scope = FORM.scope(at, None)
    (tick,) = _edits(at, scope, "- [x] Book the hall")
    assert isinstance(tick, WritePart)
    (body, mark) = _edits(at, scope, "- Book the hall")
    assert isinstance(body, WritePart) and isinstance(mark, ShapePart)


def _edits(at: ArtifactAt, scope: tuple[str, ...], text: str) -> tuple[object, ...]:
    edits = asyncio.run(FORM.rewrite(at, scope, text, ids_from(9)))
    assert isinstance(edits, tuple)
    return edits


def test_an_item_put_after_a_lower_one_is_as_deep() -> None:
    at = made(FORM, PLAN)
    flask = id_of(at, "In a flask")
    place = Place(None, flask, flask)
    edits = asyncio.run(FORM.insert(at, place, "- With a cup", ids_from(9)))
    assert isinstance(edits, tuple)
    after = whole(with_edits(at, edits))
    assert "    - In a flask\n    - With a cup\n- Cake" in after


def test_an_item_is_as_deep_as_the_one_it_is_put_beside() -> None:
    at = made(FORM, PLAN)
    for beside in ("Soup", "Cake"):
        place = Place(None, id_of(at, "In a flask"), id_of(at, beside))
        edits = asyncio.run(FORM.insert(at, place, "- Pie", ids_from(9)))
        assert isinstance(edits, tuple)
        after = whole(with_edits(at, edits))
        assert "    - In a flask\n- Pie\n- Cake" in after


def test_text_that_says_nothing_is_not_put_in() -> None:
    at = made(FORM, PLAN)
    place = Place(None, "last")
    for text in ("  ", "[p-0123456789ab]"):
        done = asyncio.run(FORM.insert(at, place, text, ids_from(9)))
        assert isinstance(done, Unreadable)


def test_a_title_with_a_date_above_it_still_stands_for_itself() -> None:
    at = made(FORM, "By Noor, 3 May.\n\n# Plan\n\nHello.\n\n## Food\n\n- Bread")
    assert labels(at, FORM.scope(at, id_of(at, "Plan"))) == ["Plan"]


@pytest.mark.parametrize(
    "kept",
    [
        "1998. It was good.\n      - Very",
        "```chart\ntype: bar\nDay, Cups\nSat, 0.00005\n```",
        "Hello<br>",
        "Hello<br>you",
        "# A<br>B",
        "```markdown\n# Hi\n```",
        "- a\n\n  b\n    - c",
    ],
)
def test_a_change_elsewhere_leaves_a_part_as_it_was(kept: str) -> None:
    at = made(FORM, f"{kept}\n\nSome words.")
    text = whole(at).replace("Some words", "Other words")
    (edit,) = _edits(at, FORM.scope(at, None), text)
    assert isinstance(edit, WritePart) and edit.part_id == at.parts[-1].part_id


def test_a_block_of_markdown_code_stays_one_when_it_is_changed() -> None:
    at = made(FORM, "Before.\n\n```markdown\n# Hi\n- x\n```")
    code = FORM.scope(at, at.parts[1].part_id)
    (edit,) = _edits(at, code, FORM.written(at, code).replace("Hi", "Ho"))
    assert isinstance(edit, WritePart) and edit.body["text"] == "# Ho\n- x"


def test_a_short_document_is_shown_whole_with_ids() -> None:
    at = made(FORM, "# Plan\n\n| a | b |\n|---|---|\n| 1 | 2 |")
    assert asyncio.run(FORM.shown(at, None)) == (
        "[p-000000000001] # Plan\n[p-000000000002]\n| a | b |\n| --- | --- |\n| 1 | 2 |"
    )


def test_a_long_document_is_shown_as_its_sections_and_a_section_whole() -> None:
    long = "Words about food. " * 1_000
    at = made(
        FORM, f"# Plan\n\nHello.\n\n## Food\n\n{long}\n\n## Rain\n\n## Sun\n\n{long}"
    )
    shown = asyncio.run(FORM.shown(at, None))
    assert isinstance(shown, str)
    food, rain = id_of(at, "Food"), id_of(at, "Rain")
    assert f"[{food}] ## Food (17,999 characters)" in shown
    assert f"[{rain}] ## Rain (empty)" in shown
    assert "Words about" not in shown
    # Nothing else would name what stands before the first section.
    assert f"[{id_of(at, 'Hello.')}] paragraph: Hello. (6 characters)" in shown
    section = asyncio.run(FORM.shown(at, food))
    assert isinstance(section, str) and "Words about" in section


def test_a_long_document_is_written_anew_in_seconds() -> None:
    lines = [f"Line {n} says that number {n * 7} came to lunch." for n in range(1500)]
    at = made(FORM, "\n\n".join(lines))
    changed = [line.replace("lunch", "supper") for line in lines]
    began = time.monotonic()
    after = rewritten(at, None, "\n\n".join(changed))
    assert time.monotonic() - began < 5
    assert [p.part_id for p in after.parts] == [p.part_id for p in at.parts]


def test_a_line_put_into_a_list_of_thousands_leaves_the_others_alone() -> None:
    lines = [f"- {n % 50} cups" for n in range(3_000)]
    at = made(FORM, "\n".join(lines))
    text = "\n".join((*lines[:1_500], "- No cups", *lines[1_500:]))
    (edit,) = _edits(at, FORM.scope(at, None), text)
    assert isinstance(edit, AddPart) and edit.after == at.parts[1_499].part_id


def test_one_change_in_a_list_of_thousands_is_worked_out_at_once() -> None:
    lines = [f"- {n % 50} cups" for n in range(10_000)]
    at = made(FORM, "\n".join(lines))
    text = "\n".join((*lines[:5_000], "- No cups", *lines[5_001:]))
    began = time.monotonic()
    (edit,) = _edits(at, FORM.scope(at, None), text)
    assert time.monotonic() - began < 5
    assert isinstance(edit, WritePart) and edit.part_id == at.parts[5_000].part_id


FAULTY = """\
| Who | What | |
|---|---|---|
| Noor | soup | 12 |
| Ivo | | |

```chart
type: pie
Sat, many
```"""


def test_what_code_finds_wrong_names_the_part_and_the_place() -> None:
    at = made(FORM, FAULTY)
    table, chart = (part.part_id for part in at.parts)
    assert asyncio.run(FORM.faults(at)) == (
        f'The table {table}: the row "Noor" has more places than there are columns'
        ' with a name. "12" stands in column 3, which has none.',
        f'The table {table}: the row "Ivo" is empty but for its first place.',
        f"The chart {chart} can't be drawn. Its first line must be `type: line` or"
        " `type: bar`.",
        f"The chart {chart} can't be drawn. It has no rows. Each row is a name, a"
        " comma and a number.",
    )
    assert "type: pie\nSat, many" in whole(at)


@pytest.mark.parametrize(
    ("row", "says"),
    [
        ("Sat, 1,200", "must have 2 places"),
        ("Sat, 30%", '"30%" must be a plain number'),
        ("Sat", "must have 2 places"),
    ],
)
def test_a_row_of_a_chart_that_is_no_name_and_number_is_told(
    row: str, says: str
) -> None:
    at = made(FORM, f"```chart\ntype: bar\nDay, Cups\nFri, 3\n{row}\n```")
    faults = asyncio.run(FORM.faults(at))
    assert isinstance(faults, tuple)
    (fault,) = faults
    assert says in fault
