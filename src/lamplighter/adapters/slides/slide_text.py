"""Slides as the model writes them, turned into parts to save and back again."""

from dataclasses import dataclass, replace

from lamplighter.adapters.slides.slide_css import (
    clean_css,
    only_for_new,
    without_rules_of,
    wrong_in_css,
)
from lamplighter.adapters.slides.slide_parts import (
    Box,
    Slide,
    matched,
    put_together,
    same_sort,
    take_apart,
    without_ids,
)
from lamplighter.adapters.slides.slide_tags import (
    NOTES,
    PLACE,
    Tag,
    read_tags,
    written,
)
from lamplighter.ports import FIRST, LAST

# A talk of an hour has fewer. One deck is one answer of the model.
MOST_SLIDES = 60


@dataclass(frozen=True, slots=True)
class Deck:
    """The style all slides share, and the slides in order."""

    css: str
    slides: tuple[Slide, ...]


@dataclass(frozen=True, slots=True)
class NotSlides:
    """The text can't be saved as slides. Each line tells the model what to mend."""

    wrong: tuple[str, ...]


def read_deck(text: str) -> Deck | NotSlides:
    """Read a whole deck: one style, then a section for each slide."""
    read = read_tags(text)
    css = clean_css(read.css)
    wrong = [*read.wrong, *wrong_in_css(css)]
    if any(tag.name != "section" for tag in read.tags):
        wrong.append("Put everything that shows inside a <section>.")
    sections = [tag for tag in read.tags if tag.name == "section"]
    if not 0 < len(sections) <= MOST_SLIDES:
        wrong.append(f"Write from 1 to {MOST_SLIDES} slides, each a <section>.")
    slides: list[Slide] = []
    for number, section in enumerate(sections, 1):
        slide, faults = _slide(section)
        slides.append(slide)
        wrong.extend(f"Slide {number}: {fault}" for fault in faults)
    return NotSlides(tuple(wrong)) if wrong else Deck(css, tuple(slides))


def read_slides(text: str, deck: str) -> Deck | NotSlides:
    """Read one or more slides to add to a deck, with rules for them alone.

    `deck` is all of it as it is. A rule that it has already is left out, and one
    that could reach the other slides is refused here: a model that only adds a
    slide didn't mean to change them.
    """
    read = read_tags(text)
    css = without_rules_of(clean_css(read.css), clean_css(read_tags(deck).css))
    wrong = [*read.wrong, *wrong_in_css(css)]
    if not only_for_new(css, deck):
        wrong.append(
            "Beside a slide, give only rules for classes that no other slide has."
            " Change the deck's style in its own part."
        )
    if not read.tags or any(tag.name != "section" for tag in read.tags):
        wrong.append("Write each slide as one <section>.")
        return NotSlides(tuple(wrong))
    slides: list[Slide] = []
    for section in read.tags:
        slide, faults = _slide(section)
        slides.append(slide)
        wrong.extend(faults)
    return NotSlides(tuple(wrong)) if wrong else Deck(css, tuple(slides))


def read_slide_again(text: str, before: Slide) -> Slide | NotSlides:
    """Read a slide's changed text. A box that kept its id is the same box."""
    read = read_tags(text)
    if len(read.tags) != 1 or read.tags[0].name != "section" or read.css:
        return NotSlides((*read.wrong, "Write the slide as one <section>."))
    slide, faults = _slide(read.tags[0])
    wrong = (*read.wrong, *faults)
    return NotSlides(wrong) if wrong else matched(slide, before)


def read_box(text: str, before: Box) -> Box | NotSlides:
    """Read a box's changed text. It may change its kind of words, not into two."""
    read = read_tags(text)
    if len(read.tags) != 1 or read.css:
        return NotSlides((*read.wrong, "Write the box as one element."))
    slide, faults = _slide(Tag("section", (), (read.tags[0],)))
    wrong = [*read.wrong, *faults]
    if not wrong and (len(slide.boxes) != 1 or not _is_place(slide.frame.inside)):
        wrong.append("Write the box as one element, or change the whole slide.")
    if not wrong and not same_sort(slide.boxes[0].kind, before.kind):
        wrong.append(
            f"This box is a {before.kind}. To make it something else, change the slide."
        )
    if wrong:
        return NotSlides(tuple(wrong))
    return replace(before, kind=slide.boxes[0].kind, tag=slide.boxes[0].tag)


def read_slide_with(text: str, before: Slide, after: str) -> Slide | NotSlides:
    """Read boxes to add to a slide, and give the slide with them.

    `after` is the id of the box they follow, `FIRST` or `LAST`. They come
    where that box stands in the frame, so beside it in the same block.
    """
    read = read_tags(text)
    if read.css or any(tag.name in ("section", NOTES) for tag in read.tags):
        return NotSlides((*read.wrong, "Write only the boxes that are new."))
    alone, faults = _slide(Tag("section", (), read.tags))
    wrong = (*read.wrong, *faults)
    if wrong:
        return NotSlides(wrong)
    whole = put_together(replace(before, notes=""), with_ids=True)
    # An id in the new text is of a box that is there already.
    new = tuple(without_ids(tag) for tag in read.tags)
    if after == FIRST:
        whole = replace(whole, inside=(*new, *whole.inside))
    elif after == LAST:
        whole = replace(whole, inside=(*whole.inside, *new))
    else:
        whole = _with_after(whole, after, new)
    slide, wrong = take_apart(whole)
    if wrong:
        return NotSlides(wrong)
    if len(slide.boxes) != len(before.boxes) + len(alone.boxes):
        # A box added inside another one's words would melt into it.
        return NotSlides(("There is no room for a box there. Change the slide.",))
    return matched(replace(slide, notes=before.notes), before)


def read_style(text: str) -> str | NotSlides:
    """Read the deck's changed style, with or without its style element."""
    read = read_tags(text)
    css = clean_css(read.css if "<style" in text.lower() else text)
    wrong = wrong_in_css(css)
    return NotSlides(wrong) if wrong else css


def read_added_rules(text: str) -> str | NotSlides | None:
    """Read rules to add to the deck's style, or None when it's something else."""
    read = read_tags(text)
    in_style = read.css and not read.tags and not read.wrong
    bare = "<" not in text and "{" in text and "}" in text
    return read_style(text) if in_style or bare else None


def slide_text(slide: Slide, with_ids: bool) -> str:
    """Write a slide as the model writes one, its boxes with their ids if asked."""
    return written(put_together(slide, with_ids))


def _slide(section: Tag) -> tuple[Slide, tuple[str, ...]]:
    slide, wrong = take_apart(section)
    if any(each.name == "section" for each in section.every() if each is not section):
        wrong = (*wrong, "A slide can't hold another <section>.")
    return slide, wrong


def _with_after(tag: Tag, part_id: str, new: tuple[Tag, ...]) -> Tag:
    inside: list[Tag | str] = []
    for each in tag.inside:
        if isinstance(each, str):
            inside.append(each)
            continue
        inside.append(_with_after(each, part_id, new))
        if each.get("id") == part_id:
            inside += new
    return replace(tag, inside=tuple(inside))


def _is_place(inside: tuple[Tag | str, ...]) -> bool:
    return len(inside) == 1 and isinstance(inside[0], Tag) and inside[0].name == PLACE
