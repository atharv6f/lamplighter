"""A deck is read into parts, written back, changed in one place, and checked."""

import pytest

from lamplighter.adapters.slides import SlidesForm
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    Failure,
    LaidOutSlide,
    LaidOutSlides,
    MovePart,
    Place,
    ShapePart,
    SlideFault,
    TakeOutPart,
    Unreadable,
    WritePart,
)
from tests.artifact_kit import part_id
from tests.slides.kit import (
    DECK,
    STYLE,
    MadeUpLayout,
    ids_from,
    named,
    rewritten,
    run,
    saved,
    text_of,
    with_body,
)

HEADING = "Bread sells out by noon"
FORM = SlidesForm(MadeUpLayout())


def refused(text: str) -> str:
    """Give what a model is told of a deck that can't be saved."""
    found = FORM.read(text, ids_from(1))
    assert isinstance(found, Unreadable), found
    return " ".join(found.problems)


def test_a_deck_becomes_a_style_and_slides_with_a_part_for_each_box() -> None:
    at = saved()
    assert [(part.kind, FORM.word(at, part), part.parent) for part in at.parts] == [
        ("style", "style", None),
        ("slide", "slide", None),
        ("text", "heading", part_id(2)),
        ("text", "text", part_id(2)),
        ("text", "text", part_id(2)),
        ("slide", "slide", None),
        ("text", "heading", part_id(6)),
        ("table", "table", part_id(6)),
        ("chart", "chart", part_id(6)),
    ]
    assert FORM.label(at, part_id(2)) == f"1. {HEADING}"
    assert FORM.label(at, part_id(6)) == "2. What it costs"


def test_what_is_written_makes_the_same_parts_again() -> None:
    at = saved()
    assert saved(text_of(at)).parts == at.parts


def test_only_what_is_shown_to_be_changed_has_ids() -> None:
    at = saved()
    assert "p-0" not in text_of(at)
    shown = run(FORM.shown(at, None))
    assert isinstance(shown, str)
    assert all(part.part_id in shown for part in at.parts)
    one = run(FORM.shown(at, part_id(2)))
    assert isinstance(one, str)
    assert HEADING in one and "What it costs" not in one


def test_a_long_deck_is_shown_as_a_list_of_its_slides() -> None:
    slide = "<section><h1>{}</h1><p>" + "word " * 500 + "</p></section>"
    deck = "".join(slide.format(f"Slide {n}") for n in range(20))
    at = saved(f"<style>{STYLE}</style>{deck}")
    shown = run(FORM.shown(at, None))
    assert isinstance(shown, str)
    assert len(shown) < 3_000
    assert f"{named(at, '7. Slide 6')} slide: 7. Slide 6" in shown


def test_a_box_changed_alone_leaves_every_other_part_as_it_was() -> None:
    at = saved()
    edits, after = rewritten(at, part_id(3), "<h1>Bread is gone by 11</h1>")
    (edit,) = edits
    assert isinstance(edit, WritePart)
    assert (edit.part_id, edit.words) == (part_id(3), "Bread is gone by 11")
    assert text_of(after) == text_of(at).replace(HEADING, "Bread is gone by 11")


def test_a_heading_can_become_a_list_and_no_box_of_words_a_table() -> None:
    at = saved()
    _, after = rewritten(at, part_id(3), "<ul><li>Rye</li><li>Oat</li></ul>")
    assert FORM.word(after, after.parts[2]) == "list"
    table = "<table><tr><td>a</td></tr><tr><td>b</td></tr></table>"
    found = run(
        FORM.rewrite(at, FORM.scope(at, part_id(3)), table, ids_from(100)),
    )
    assert isinstance(found, Unreadable)
    assert "To make it something else, change the slide." in found.problems[0]


def test_the_same_text_again_gives_no_edits() -> None:
    at = saved()
    for part in at.parts:
        text = FORM.written(at, FORM.scope(at, part.part_id))
        assert rewritten(at, part.part_id, text)[0] == ()
    assert rewritten(at, None, text_of(at))[0] == ()


def test_a_slide_written_again_keeps_the_boxes_that_stay() -> None:
    at = saved()
    text = (
        f'<section class="tall"><h1 id="{part_id(3)}">{HEADING}</h1><p>9/10</p>'
        "<p>New last</p></section>"
    )
    edits, after = rewritten(at, part_id(2), text)
    boxes = [part.part_id for part in after.parts if part.parent == part_id(2)]
    assert boxes == [part_id(3), part_id(5), part_id(100)]
    assert TakeOutPart(part_id(4), 1) in edits
    assert any(isinstance(edit, ShapePart) for edit in edits)
    assert "Ask who came too late." not in text_of(after)


def test_boxes_put_in_another_order_are_moved_and_stay_the_same_boxes() -> None:
    at = saved()
    text = (
        f'<section><p id="{part_id(5)}">9/10</p><h1 id="{part_id(3)}">{HEADING}</h1>'
        f'<p id="{part_id(4)}">On 9 of 10 <b>Saturdays</b></p></section>'
    )
    edits, after = rewritten(at, part_id(2), text)
    boxes = [part.part_id for part in after.parts if part.parent == part_id(2)]
    assert boxes == [part_id(5), part_id(3), part_id(4)]
    assert MovePart(part_id(5), 1, part_id(2), FIRST) in edits
    assert f"<section><p>9/10</p><h1>{HEADING}</h1><p>On 9" in text_of(after)


def test_a_new_style_changes_the_style_alone() -> None:
    at = saved()
    css = STYLE.replace("#ffffff", "#112233")
    edits, _ = rewritten(at, part_id(1), f"<style>{css}</style>")
    assert edits == (WritePart(part_id(1), 1, {"css": css}),)


@pytest.mark.parametrize(
    "text", ["h1 { color: red }", "<style>h1 { color: red }</style>"]
)
@pytest.mark.parametrize("after", [FIRST, part_id(1), LAST])
def test_rules_that_are_added_go_after_those_of_the_style(
    after: str, text: str
) -> None:
    edits = run(FORM.insert(saved(), Place(None, after), text, ids_from(100)))
    css = f"{STYLE}\nh1 {{ color: red }}"
    assert edits == (WritePart(part_id(1), 1, {"css": css}),)


@pytest.mark.parametrize(
    "text",
    [
        "Make the headings {bold}<script>go()</script>",
        "h1 { background: url(https://example.com/a.png) }",
        "Make the headings red.",
    ],
)
def test_what_is_no_rule_is_not_added_to_the_style(text: str) -> None:
    found = run(FORM.insert(saved(), Place(None, LAST), text, ids_from(100)))
    assert isinstance(found, Unreadable)


def test_a_deck_written_again_keeps_a_slide_that_stays_and_adds_the_new_one() -> None:
    at = saved()
    new = "<section><h1>Why now</h1></section>\n"
    text = text_of(at).replace(
        '<section class="split">', new + '<section class="split">'
    )
    edits, after = rewritten(at, None, text)
    assert all(isinstance(edit, AddPart) for edit in edits)
    slides = [part.name for part in after.parts if part.kind == "slide"]
    assert slides == ["Why now", HEADING, "What it costs"]


@pytest.mark.parametrize(
    ("after", "order"),
    [
        (FIRST, ["Why now", HEADING, "What it costs"]),
        (part_id(2), [HEADING, "Why now", "What it costs"]),
        (LAST, [HEADING, "What it costs", "Why now"]),
    ],
)
def test_a_slide_is_added_where_it_is_asked_for(after: str, order: list[str]) -> None:
    at = saved()
    text = "<section><h1>Why now</h1></section>"
    edits = run(FORM.insert(at, Place(None, after), text, ids_from(100)))
    assert isinstance(edits, tuple)
    parts = with_edits(at, edits).parts
    assert [part.name for part in parts if part.kind == "slide"] == order
    assert parts[0].kind == "style"


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (FIRST, '<section class="split"><p>New</p><div><h1>'),
        (part_id(3), f"{HEADING}</h1><p>New</p><p>On 9"),
        (LAST, "<p>9/10</p></div><p>New</p><aside>"),
    ],
)
def test_a_box_is_added_beside_the_one_it_follows(after: str, expected: str) -> None:
    at = saved()
    edits = run(FORM.insert(at, Place(part_id(2), after), "<p>New</p>", ids_from(100)))
    assert isinstance(edits, tuple)
    assert expected in text_of(with_edits(at, edits))
    assert sum(isinstance(edit, AddPart) for edit in edits) == 1


@pytest.mark.parametrize(
    ("parent", "text"),
    [
        (part_id(3), "<p>New</p>"),
        (part_id(2), "<section><p>New</p></section>"),
        (part_id(2), "<style>p { color: red }</style><p>New</p>"),
        (None, "<p>New</p>"),
    ],
)
def test_what_can_not_go_there_is_refused(parent: str | None, text: str) -> None:
    place = Place(parent, LAST)
    found = run(FORM.insert(saved(), place, text, ids_from(100)))
    assert isinstance(found, Unreadable)


@pytest.mark.parametrize(
    ("css", "told"),
    [
        ("p { background: url(//a.example/x) }", "an address"),
        ("p { background: u/**/rl(x); color: \\75rl }", "backslashes"),
        ("@import 'x';", "@ rule"),
        ("p { background: -webkit-image-set('x' 1x) }", "an address"),
        ("p { color: red", "is missing"),
    ],
)
def test_a_style_that_could_reach_out_or_break_out_is_refused(
    css: str, told: str
) -> None:
    slide = "<section><h1>Hello</h1></section>"
    assert told in refused(f"<style>{css}</style>{slide}")


def test_an_element_s_own_style_can_not_reach_out_either() -> None:
    style = "background: url(//a.example/x)"
    assert "an address" in refused(
        f'<section><div style="{style}"><h1>Hello</h1></div></section>'
    )
    assert "an address" in refused(
        f'<section><h1>Hello <b style="{style}">you</b></h1></section>'
    )


@pytest.mark.parametrize(
    "text",
    [
        "<section><h1>Hi</h1><script>steal()</script></section>",
        "<section><h1>Hi</h1><img src=//a.example/x></section>",
        "<section><h1>Hi</h1><svg onload=steal()></svg></section>",
        "<section><h1>Hi</h1><iframe src=x></iframe></section>",
        "<h1>No slide</h1>",
        "<section></section>",
        "<section><section><h1>Hi</h1></section></section>",
        "<section><h1>Hi</h1></section>" * 61,
        "",
    ],
)
def test_what_is_no_deck_is_refused_in_words(text: str) -> None:
    assert refused(text)


def test_nothing_of_an_attribute_that_does_something_is_kept() -> None:
    at = saved(
        '<section onclick="steal()"><h1 onload=x href=y class=big>Hi</h1></section>'
    )
    text = text_of(at)
    assert '<h1 class="big">Hi</h1>' in text
    assert "steal" not in text and "href" not in text


def test_words_that_look_like_tags_stay_words() -> None:
    at = saved("<section><h1>1 &lt; 2 &amp; &lt;script&gt;</h1></section>")
    assert "<h1>1 &lt; 2 &amp; &lt;script&gt;</h1>" in text_of(at)


def test_a_good_deck_has_no_faults_and_is_laid_out_at_its_version() -> None:
    layout = MadeUpLayout()
    at = saved()
    assert run(SlidesForm(layout).faults(at)) == ()
    assert layout.asked == [(at.head.artifact_id, at.version, None)]


def test_a_company_color_is_never_the_one_to_change() -> None:
    fault = SlideFault(
        kind="unreadable",
        part_id=part_id(5),
        words="9/10",
        color="#ffffff",
        behind="#ffd400",
        contrast=1.4,
        needs=4.5,
    )
    slide = LaidOutSlide(part_id(2), "ffffff", (), (fault,))
    layout = MadeUpLayout(LaidOutSlides((slide,)))
    (told,) = _told(run(SlidesForm(layout).faults(saved())))
    assert told.startswith(part_id(5))
    assert "Change the color of the text, not #ffd400." in told


def _told(found: tuple[str, ...] | Failure) -> tuple[str, ...]:
    assert not isinstance(found, Failure), found
    return found


def test_faults_of_the_parts_are_told_even_when_nothing_could_look() -> None:
    closed = Failure("unavailable", "none", "The app is closed.", "made_up")
    form = SlidesForm(MadeUpLayout(closed))
    assert run(form.faults(saved())) == closed
    plain = saved(DECK.replace("var(--heading-font)", "Georgia"))
    (told,) = _told(run(form.faults(plain)))
    assert "--heading-font" in told


@pytest.mark.parametrize(
    ("font", "is_told"),
    [
        ("", False),
        ("font: 600 90px/1.1 var(--heading-font);", False),
        ("font-family: inherit;", False),
        ("font: 600 90px Georgia;", True),
        ("font-family: Georgia, serif", True),
    ],
)
def test_only_a_font_of_the_deck_s_own_is_told(font: str, is_told: bool) -> None:
    # A deck that names none has those of the look already.
    deck = DECK.replace("font-family: var(--heading-font);", font)
    form = SlidesForm(MadeUpLayout(LaidOutSlides(())))
    told = _told(run(form.faults(saved(deck))))
    assert any("Leave out font-family" in each for each in told) == is_told


@pytest.mark.parametrize(
    ("words", "told"),
    [
        ("Aug,1,200", "Aug"),
        ("Aug", "Aug"),
        ("Aug,many", "many"),
        ("", "at least two names"),
    ],
)
def test_a_chart_whose_numbers_can_not_be_read_is_told(words: str, told: str) -> None:
    at = with_body(
        saved(), part_id(9), f'<x-chart type="line" data="{words}"></x-chart>'
    )
    (fault,) = _told(run(FORM.faults(at)))
    assert fault.startswith(part_id(9)) and told in fault


def test_what_a_file_would_lose_is_told_and_not_refused() -> None:
    at = saved(DECK.replace("</style>", "li::before { content: '1' }</style>"))
    (fault,) = _told(run(FORM.faults(at)))
    assert "::before" in fault


def test_end_tags_that_were_left_out_are_put_in() -> None:
    short = (
        "<section><div><p>One<div>Two</div><p>Three<br>four</div>"
        "<ul><li>Bread<ul><li>Rye<li>Oat</ul><li><em>Soup</em></ul>"
        "<table><tr><th>Item<th>EUR<tr><td>Oven<td>900</table></section>"
    )
    whole = (
        "<section><div><p>One</p><div>Two</div><p>Three<br>four</p></div>"
        "<ul><li>Bread<ul><li>Rye</li><li>Oat</li></ul></li><li><i>Soup</i></li></ul>"
        "<table><tr><th>Item</th><th>EUR</th></tr><tr><td>Oven</td><td>900</td></tr>"
        "</table></section>"
    )
    assert text_of(saved(short)) == text_of(saved(whole))
    assert "<li>Bread<ul><li>Rye</li><li>Oat</li></ul></li>" in text_of(saved(short))


def test_a_chart_s_numbers_are_words_a_search_finds_and_letters_are_no_blocks() -> None:
    at = saved(
        '<section><p>On <b>Satur</b>days</p><x-chart type="bar" '
        'data="Aug,12;Sep,19"></x-chart></section>'
    )
    parts = FORM.read(
        '<section><p>On <b>Satur</b>days</p><x-chart type="bar" '
        'data="Aug,12;Sep,19"></x-chart></section>',
        ids_from(1),
    )
    assert isinstance(parts, tuple)
    assert [part.words for part in parts if part.parent] == [
        "On Saturdays",
        "Aug 12 Sep 19",
    ]
    assert FORM.label(at, part_id(3)) == "On Saturdays"


@pytest.mark.parametrize(
    ("fault", "says"),
    [
        (SlideFault("off_slide", "p-1", "Oven"), "runs off the slide"),
        (SlideFault("cut_off", "p-1", "Oven"), "runs out of its block"),
        (SlideFault("overlap", "p-1", "Oven", behind="Bread"), 'lies on "Bread"'),
        (SlideFault("covered", "p-1", "Oven"), "lies under something"),
        (SlideFault("small", "p-1", "Oven", needs=24), "is too small"),
    ],
)
def test_each_fault_the_app_finds_is_told_with_its_box(
    fault: SlideFault, says: str
) -> None:
    laid_out = LaidOutSlides((LaidOutSlide("p-9", "ffffff", (), (fault,)),))
    (found,) = asked(laid_out)
    assert found.startswith('p-1, "Oven": ' + says)


def asked(laid_out: LaidOutSlides) -> tuple[str, ...]:
    """Give what a model is told of a deck that is laid out like this."""
    found = run(SlidesForm(MadeUpLayout(laid_out)).faults(saved()))
    assert isinstance(found, tuple)
    return found


def changed(at: ArtifactAt, text: str, part: str | None = None) -> ArtifactAt:
    """Give the deck after one of its parts, or all of it, was written anew."""
    return rewritten(at, part, text)[1]


THREE = "".join(
    f"<section><h1>{name}</h1><p>{name} is good for a long walk</p></section>"
    for name in ("Rye", "Oat", "Fig")
)


def test_a_box_from_another_slide_stands_beside_the_one_with_its_place() -> None:
    at = saved()
    heading, there = part_id(3), part_id(6)
    at = with_edits(at, (MovePart(heading, 1, there, part_id(8)),))
    boxes = [part.part_id for part in at.parts if part.parent == there]
    assert HEADING in text_of(at, there)
    assert rewritten(at, there, text_of(at, there))[0] == ()
    # A change on that slide keeps every box, and gives each its own place.
    at = changed(at, text_of(at, there).replace("Oven", "Mixer"), there)
    after = [part for part in at.parts if part.parent == there]
    assert sorted(part.part_id for part in after) == sorted(boxes)
    assert len({str(part.settings["place"]) for part in after}) == len(after)


@pytest.mark.parametrize(
    "text",
    [
        "<b>Bold</b> and the rest",
        "Sales <b>up</b>",
        "<p>One</p> and <p>two</p>",
    ],
)
def test_words_outside_every_element_are_never_dropped(text: str) -> None:
    at = saved()
    for ask in (
        FORM.rewrite(at, (part_id(4),), text, ids_from(50)),
        FORM.insert(at, Place(part_id(2), LAST), text, ids_from(50)),
        FORM.insert(at, Place(None, LAST), DECK_OF_ONE + text, ids_from(50)),
    ):
        found = run(ask)
        assert isinstance(found, Unreadable)
        assert "outside every element" in " ".join(found.problems)


DECK_OF_ONE = "<section><p>One</p></section>"


def test_a_deck_copied_as_it_was_shown_or_in_a_fence_is_read() -> None:
    at = saved()
    shown = run(FORM.shown(at, None))
    assert isinstance(shown, str)
    assert rewritten(at, None, shown)[0] == ()
    assert text_of(saved(f"```html\n{DECK}\n```")) == text_of(at)


def test_the_space_and_the_break_between_words_stay() -> None:
    at = saved(
        "<section><div><b>9 of 10</b> <span>days</span></div>"
        "<div><b>A</b><br><span>B</span></div>"
        "<div><div class='dot'></div><b>9</b> <i>left</i></div></section>"
    )
    text = text_of(at)
    assert "<b>9 of 10</b> <span>days</span>" in text
    assert "<b>A</b><br><span>B</span>" in text
    assert "<b>9</b> <i>left</i>" in text


def test_a_slide_put_first_or_left_out_leaves_the_others_their_ids() -> None:
    at = saved(THREE)
    slides = [part.part_id for part in at.parts if part.kind == "slide"]
    boxes = {part.part_id for part in at.parts if part.kind == "text"}
    rye, oat, fig = text_of(at).split("<section>")[1:]
    style, front = text_of(at).split("<section>")[0], "<section>"
    turned = changed(at, style + front + fig + front + rye + front + oat)
    assert [part.part_id for part in turned.parts if part.kind == "slide"] == [
        slides[2],
        slides[0],
        slides[1],
    ]
    assert {part.part_id for part in turned.parts if part.kind == "text"} == boxes
    # The first slide goes, and one word of the second changes.
    fewer = changed(at, style + front + oat.replace("long", "short") + front + fig)
    assert [part.part_id for part in fewer.parts if part.kind == "slide"] == slides[1:]


def test_the_ids_in_a_deck_say_which_slide_is_which() -> None:
    at = saved(THREE)
    slides = [part.part_id for part in at.parts if part.kind == "slide"]
    shown = run(FORM.shown(at, None))
    assert isinstance(shown, str)
    first = shown.index("<section>")
    second = shown.index("<section>", first + 1)
    text = shown[:first] + shown[second:].replace("Oat is good for a long walk", "No")
    text = text.replace(">Oat<", ">Barley<")
    after = changed(at, text)
    assert [part.part_id for part in after.parts if part.kind == "slide"] == slides[1:]


def test_new_slides_come_first_also_when_another_was_moved_there() -> None:
    at = saved(THREE)
    fig = [part.part_id for part in at.parts if part.kind == "slide"][2]
    at = with_edits(at, (MovePart(fig, 1, None, FIRST),))
    new = run(FORM.insert(at, Place(None, FIRST), DECK_OF_ONE, ids_from(50)))
    assert isinstance(new, tuple)
    named_now = [part.name for part in with_edits(at, new).parts if part.name]
    assert [each for each in named_now if each != "Style"] == [
        "One",
        "Fig",
        "Rye",
        "Oat",
    ]
    assert rewritten(at, None, text_of(at))[0] == ()


def test_notes_keep_their_lines_and_a_place_whose_box_went_changes_nothing() -> None:
    at = saved(
        "<section><p>One</p><p>Two</p><aside>Ask who.</aside>"
        "<aside><p>Then</p><p>wait\nhere.</p></aside></section>"
    )
    slide = part_id(2)
    assert at.parts[1].body["notes"] == "Ask who.\nThen\nwait here."
    assert rewritten(at, slide, text_of(at, slide))[0] == ()
    at = with_edits(at, (TakeOutPart(part_id(3), 1),))
    assert rewritten(at, slide, text_of(at, slide))[0] == ()


def test_a_box_of_words_whose_id_is_on_a_table_becomes_a_new_part() -> None:
    at = saved()
    table = f'<table id="{part_id(4)}"><tr><th>A</th></tr><tr><td>1</td></tr></table>'
    text = text_of(at, part_id(2)).replace("</div>", f"{table}</div>", 1)
    text = text.replace("<p>On 9 of 10 <b>Saturdays</b></p>", "")
    at = changed(at, text, part_id(2))
    (made,) = [p for p in at.parts if p.kind == "table" and p.parent == part_id(2)]
    assert made.part_id != part_id(4)


def test_an_id_in_new_text_takes_no_part_over() -> None:
    at = saved()
    twin = f'<p id="{part_id(4)}">New</p>'
    new = run(FORM.insert(at, Place(part_id(2), FIRST), twin, ids_from(50)))
    assert isinstance(new, tuple)
    after = {part.part_id: part for part in with_edits(at, new).parts}
    assert after[part_id(4)] == at.parts[3]


@pytest.mark.parametrize(
    ("inside", "says"),
    [
        ("<p>a</p>" * 101, "far too much"),
        ("<p>" + "<b>a</b>" * 1_500 + "</p>", "far too much"),
        ("<table><tr><td rowspan=0>1</td></tr></table>", "rowspan as a number"),
        ("<table><tr><td colspan=1000>1</td></tr></table>", "colspan as a number"),
    ],
)
def test_a_slide_that_would_take_minutes_is_refused(inside: str, says: str) -> None:
    assert says in refused(f"<section>{inside}</section>")


def test_many_boxes_that_say_the_same_are_told_apart_in_a_moment() -> None:
    at = saved("<section>" + "<p>a</p>" * 100 + "</section>")
    text = "<section>" + "<p>b</p><p>a</p>" * 50 + "</section>"
    edits, after = rewritten(at, part_id(2), text)
    assert len(after.parts) == 102 and len(edits) < 200


def test_an_address_can_not_hide_between_quotes_and_comment_signs() -> None:
    style = "--a:'/*';background-image:url(https://evil.example/x);--b:'*/'"
    said = refused(f'<section><p style="{style}">Hi</p></section>')
    assert "comments" in said and "url()" in said


@pytest.mark.parametrize(
    "data", ["Aug,1,200.50;Sep,2", "Aug,1_000;Sep,2", "Aug,nan;Sep,2", "Aug,٣;Sep,2"]
)
def test_a_number_that_reads_in_two_ways_is_told(data: str) -> None:
    at = with_body(saved(), part_id(9), f'<x-chart type="bar" data="{data}"></x-chart>')
    (fault,) = _told(run(FORM.faults(at)))
    assert "number" in fault


def test_what_is_turned_or_stretched_is_told_and_a_move_is_not() -> None:
    for style in ("transform: rotate(-90deg)", "scale: 2", "transform:scaleX(2)"):
        at = with_body(saved(), part_id(4), f'<p style="{style}">Hi</p>')
        (fault,) = _told(run(FORM.faults(at)))
        assert fault.startswith(part_id(4)) and "turn or stretch" in fault
    still = "transform: translate(-50%, 0); font-stretch: normal"
    at = with_body(saved(), part_id(4), f'<p style="{still}">Hi</p>')
    assert run(FORM.faults(at)) == ()
