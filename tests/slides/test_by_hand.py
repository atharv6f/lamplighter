"""What you drag, size or color on a slide is saved there, and nothing else is."""

import time
from pathlib import Path

import pytest

from lamplighter.adapters.slides import SlidesForm
from lamplighter.adapters.slides.by_hand import with_style
from lamplighter.adapters.slides.slide_tags import Tag
from lamplighter.core.artifact_edits import edited_parts, with_edits
from lamplighter.core.artifact_replies import version_line
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    JsonObject,
    Place,
    ShapePart,
    TakeOutPart,
    Unreadable,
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
    return FORM.arranged(at, found, asked, ids_from(900))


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
    # Put where it is already, it makes no new version.
    assert arranged(now, BIG, asked) == ()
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


@pytest.mark.parametrize(
    ("style", "kept"),
    [
        ("color:red;width:calc(1px", "width:calc(1px)"),
        ("width:1px;x:(;color:red;width:2px", "width:1px;x:(;color:red;width:2px)"),
        ("x:'a;b(", "x:'a;b('"),
        ("x:(')');color:red", "x:(')')"),
        (";;", ""),
    ],
)
def test_a_style_left_open_takes_in_nothing_written_after_it(
    style: str, kept: str
) -> None:
    now = with_style(Tag("p", (("style", style),)), {"color": "var(--text)"})
    assert now.get("style") == f"{kept};color:var(--text)".lstrip(";")


def test_a_very_long_style_is_read_at_once() -> None:
    before = time.process_time()
    with_style(Tag("p", (("style", ";(" * 200_000),)), {"width": "1px"})
    assert time.process_time() - before < 2


def test_a_card_moves_after_a_box_on_it_was_taken_out() -> None:
    at = saved()
    at = with_edits(at, (TakeOutPart(UNDER, at.version),))
    asked: JsonObject = {"style": MOVED, "up": 1, "holds": [HEADING]}
    assert '<div style="translate:40px -20px"><h1>' in text_of(
        after(at, HEADING, asked), SLIDE
    )


def test_no_deck_can_be_typed_in_by_its_own_style() -> None:
    for text in (
        "<style>section{-webkit-user-modify:read-write}</style><section>a</section>",
        '<section style="-webkit-User-Modify:read-write">a</section>',
    ):
        read = FORM.read(text, ids_from(1))
        assert isinstance(read, Unreadable)
        assert any("user-modify" in each for each in read.problems)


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
    # One slide was added, and its own texts aren't changes beside it.
    assert version_line(now, FORM, edited_parts(new)) == "2. New slide"
    # The app knows the words it came with by their class, until others are typed.
    texts = [str(p.body["html"]) for p in now.parts if p.parent == part_id(50)]
    assert texts == [
        '<h2 class="to-type">New slide</h2>',
        '<p class="to-type">Type here</p>',
    ]
    # Its number and name follow the words that are typed on it later.
    _, now = rewritten(now, part_id(51), "<h2>Our prices</h2>")
    assert FORM.label(now, part_id(50)) == "2. Our prices"


def test_two_texts_of_one_slide_are_told_as_two_changes() -> None:
    line = version_line(saved(), FORM, (HEADING, UNDER))
    assert line == f"{FORM.label(saved(), HEADING)} and 1 more"
