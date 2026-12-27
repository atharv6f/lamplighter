"""What you drag, size or color on a slide is saved there, and nothing else is."""

from pathlib import Path

import pytest

from lamplighter.adapters.slides import SlidesForm
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    JsonObject,
    Place,
    ShapePart,
    WritePart,
)
from tests.artifact_kit import part_id
from tests.slides.kit import MadeUpLayout, ids_from, rewritten, run, saved, text_of

FORM = SlidesForm(MadeUpLayout())
SLIDE, HEADING, UNDER, BIG = (part_id(number) for number in (2, 3, 4, 5))
MOVED: JsonObject = {"translate": "40px -20px"}


def arranged(
    at: ArtifactAt, part: str, asked: JsonObject
) -> tuple[ArtifactEdit, ...] | None:
    (found,) = (each for each in at.parts if each.part_id == part)
    return FORM.arranged(at, found, asked)


def after(at: ArtifactAt, part: str, asked: JsonObject) -> ArtifactAt:
    edits = arranged(at, part, asked)
    assert edits is not None
    return with_edits(at, edits)


def test_a_dragged_box_keeps_its_words_and_all_else_stays() -> None:
    at = saved()
    edits = arranged(at, HEADING, {"style": MOVED})
    assert edits is not None
    (edit,) = edits
    assert isinstance(edit, WritePart) and edit.part_id == HEADING
    now = with_edits(at, edits)
    assert text_of(now, HEADING) == (
        '<h1 style="translate:40px -20px">Bread sells out by noon</h1>'
    )
    before = {each.part_id: each for each in at.parts}
    assert [p.part_id for p in now.parts if p != before[p.part_id]] == [HEADING]
    # The same place again is no change.
    assert arranged(now, HEADING, {"style": MOVED}) == ()


def test_only_the_styles_that_change_are_written_anew() -> None:
    styled = (
        "<h1 style=\"font-family: 'A;b'; TRANSLATE: 1px 2px; color: red;"
        ' width: calc(1px + (2px))">Bread</h1>'
    )
    _, at = rewritten(saved(), HEADING, styled)
    now = after(at, HEADING, {"style": {**MOVED, "color": "var(--accent)"}})
    assert text_of(now, HEADING) == (
        "<h1 style=\"font-family: 'A;b';width: calc(1px + (2px));"
        'translate:40px -20px;color:var(--accent)">Bread</h1>'
    ).replace("'", "&#x27;")


def test_a_card_moves_with_what_is_in_it() -> None:
    at = saved()
    asked: JsonObject = {"style": MOVED, "up": 1, "holds": [BIG]}
    edits = arranged(at, BIG, asked)
    assert edits is not None
    (edit,) = edits
    assert isinstance(edit, ShapePart) and edit.part_id == SLIDE
    now = with_edits(at, edits)
    card = '<div class="big" style="translate:40px -20px"><p>9/10</p></div>'
    assert card in text_of(now, SLIDE)
    assert text_of(now, HEADING) == text_of(at, HEADING)
    both: JsonObject = {"style": MOVED, "up": 1, "holds": [UNDER, HEADING]}
    assert '<div style="translate:40px -20px"><h1>' in text_of(
        after(at, UNDER, both), SLIDE
    )


@pytest.mark.parametrize(
    "asked",
    [
        # The slide itself can't be moved, nor what is above it.
        {"style": MOVED, "up": 2, "holds": [HEADING, UNDER, BIG]},
        {"style": MOVED, "up": 9, "holds": [BIG]},
        # The block holds other boxes than the ones you saw in it.
        {"style": MOVED, "up": 1, "holds": [BIG, HEADING]},
        {"style": MOVED, "up": 1},
        {"style": MOVED, "up": -1, "holds": [BIG]},
        {"style": MOVED, "up": True, "holds": [BIG]},
        {"style": MOVED, "up": 1, "holds": BIG},
        {"style": MOVED, "more": 1},
        {"style": {}},
        {"style": "translate:1px 1px"},
        {},
    ],
)
def test_what_is_not_there_or_not_asked_right_changes_nothing(
    asked: JsonObject,
) -> None:
    assert arranged(saved(), BIG, asked) is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("translate", "40px"),
        ("translate", "40px 20px;color:red"),
        ("translate", "99999px 0px"),
        ("translate", "٤px 0px"),
        ("width", "-3px"),
        ("width", 40),
        ("width", "40px\n"),
        ("background", "url(https://example.com/a.png)"),
        ("color", "red"),
        ("z-index", "9999"),
        ("position", "fixed"),
        ("rotate", "3deg"),
    ],
)
def test_no_other_style_is_ever_taken(name: str, value: object) -> None:
    asked = {"style": {**MOVED, name: value}}
    assert arranged(saved(), HEADING, asked) is None  # type: ignore[arg-type]


def test_the_style_and_a_slide_are_not_dragged() -> None:
    at = saved()
    for part in (part_id(1), SLIDE):
        assert arranged(at, part, {"style": MOVED}) is None


def test_a_deck_changed_by_hand_is_written_and_read_again_as_it_is() -> None:
    at = after(saved(), HEADING, {"style": MOVED})
    at = after(at, BIG, {"style": MOVED, "up": 1, "holds": [BIG]})
    edits, _ = rewritten(at, None, text_of(at))
    assert edits == ()


def test_the_slide_that_a_button_adds_is_one_the_service_takes() -> None:
    words = Path("mac/Sources/Core/Features/Artifacts/SlidesTurned.swift").read_text()
    _, _, rest = words.partition('newSlide = """')
    text = rest.partition('"""')[0].replace("\\\n", "").strip()
    at = saved()
    new = run(FORM.insert(at, Place(None, SLIDE), text, ids_from(50)))
    assert isinstance(new, tuple)
    now = with_edits(at, new)
    assert FORM.label(now, part_id(50)) == "2. New slide"
    # Its number and name follow the words that are typed on it later.
    _, now = rewritten(now, part_id(51), "<h2>Our prices</h2>")
    assert FORM.label(now, part_id(50)) == "2. Our prices"
