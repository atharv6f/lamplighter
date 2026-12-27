"""Slides as an artifact: one style, and a part for each slide and each box on it."""

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from lamplighter.adapters.slides.how_to import HOW_TO, told
from lamplighter.adapters.slides.slide_css import css_faults
from lamplighter.adapters.slides.slide_parts import (
    CHART_BOX,
    SLIDE,
    STYLE,
    TABLE,
    TEXT,
    Box,
    Slide,
    box_faults,
    box_of,
    one_line,
)
from lamplighter.adapters.slides.slide_tags import (
    read_saved,
    words_of,
    written,
)
from lamplighter.adapters.slides.slide_text import (
    Deck,
    NotSlides,
    read_box,
    read_deck,
    read_slide_again,
    read_slide_with,
    read_slides,
    read_style,
    slide_text,
)
from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    ArtifactType,
    Failure,
    MovePart,
    NewPartId,
    PartDraft,
    Place,
    ShapePart,
    SlidesLayout,
    TakeOutPart,
    Unreadable,
    WritePart,
    added,
)

# A deck longer than this is shown as a list of its slides.
MOST_SHOWN_CHARS = 24_000


@dataclass(frozen=True, slots=True)
class _SavedSlide:
    part: ArtifactPart
    slide: Slide
    boxes: tuple[ArtifactPart, ...]


@dataclass(frozen=True)
class SlidesForm:
    """The form of the type slides. `layout` draws a deck to check it."""

    layout: SlidesLayout

    @property
    def type(self) -> ArtifactType:
        """The type this form is of."""
        return "slides"

    @property
    def how_to(self) -> str:
        """What a model is told of how to write slides."""
        return HOW_TO

    def read(self, text: str, new_id: NewPartId) -> tuple[AddPart, ...] | Unreadable:
        """Give the style and the slides the text makes."""
        deck = read_deck(text)
        if isinstance(deck, NotSlides):
            return Unreadable(deck.wrong)
        slides = (_slide_draft(each) for each in deck.slides)
        return added((_style_draft(deck.css), *slides), None, LAST, new_id)

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give a slide with its boxes, one box, the style, or everything."""
        return tuple(
            part.part_id
            for part in at.parts
            if part_id is None or part_id in (part.part_id, part.parent)
        )

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the parts of a scope as a model writes them."""
        return "\n".join(self._texts(at, scope, with_ids=False))

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        """Give the deck or one part of it, each box with its id."""
        texts = self._texts(at, self.scope(at, part_id), with_ids=True)
        whole = "\n\n".join(texts)
        if part_id is not None or len(whole) <= MOST_SHOWN_CHARS:
            return whole
        lines = [
            f"{part.part_id} {self.word(part)}: {self.label(at, part.part_id)}"
            for part in at.parts
            if part.parent is None
        ]
        return "The deck is long. Read one of these by its id:\n" + "\n".join(lines)

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts of a scope say `text`."""
        parts = {part.part_id: part for part in at.parts}
        tops = [
            parts[each]
            for each in scope
            if each in parts and parts[each].parent not in scope
        ]
        if len(tops) != 1:
            return _deck_rewritten(at, text, new_id)
        (top,) = tops
        if top.kind == STYLE:
            css = read_style(text)
            if isinstance(css, NotSlides):
                return Unreadable(css.wrong)
            return _style_edits(at, top, css)
        if top.kind == SLIDE:
            saved = _saved_slide(at, top)
            slide = read_slide_again(text, saved.slide)
            if isinstance(slide, NotSlides):
                return Unreadable(slide.wrong)
            return _slide_edits(at, saved, slide, new_id)
        box = read_box(text, _box(top))
        if isinstance(box, NotSlides):
            return Unreadable(box.wrong)
        return _box_edits(at, top, box)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that add slides to the deck, or boxes to a slide."""
        if place.parent is None:
            slides = read_slides(text)
            if isinstance(slides, NotSlides):
                return Unreadable(slides.wrong)
            drafts = [_slide_draft(each) for each in slides]
            return added(drafts, None, _after_style(at, place.after), new_id)
        for part in at.parts:
            if part.part_id == place.parent and part.kind == SLIDE:
                saved = _saved_slide(at, part)
                slide = read_slide_with(text, saved.slide, place.after)
                if isinstance(slide, NotSlides):
                    return Unreadable(slide.wrong)
                return _slide_edits(at, saved, slide, new_id)
        return Unreadable(("Only a slide holds boxes. Name a slide to add one to.",))

    def word(self, part: ArtifactPart) -> str:
        """Give the plain word for a part: slide, style, or what the box is."""
        return part.kind if part.kind in (STYLE, SLIDE) else _box(part).kind

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give a slide's number and heading, or a box's first words."""
        numbers = [part.part_id for part in at.parts if part.kind == SLIDE]
        for part in at.parts:
            if part.part_id != part_id:
                continue
            if part.kind == SLIDE:
                return f"{numbers.index(part_id) + 1}. {part.name}"
            return (
                part.name if part.kind == STYLE else one_line(words_of(_box(part).tag))
            )
        return ""

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what code can tell from the parts, then from the slides as shown."""
        found: list[str] = []
        for part in at.parts:
            if part.kind == STYLE:
                css = str(part.body.get("css", ""))
                found += [f"{part.part_id}: {each}" for each in css_faults(css)]
            elif part.kind != SLIDE:
                found += [f"{part.part_id}: {each}" for each in box_faults(_box(part))]
        laid_out = await self.layout.lay_out(at.head.artifact_id, at.version)
        if isinstance(laid_out, Failure):
            # What is known to be wrong is worth more than "not checked".
            return tuple(found) if found else laid_out
        found += [told(fault) for slide in laid_out.slides for fault in slide.faults]
        return tuple(found)

    def _texts(self, at: ArtifactAt, scope: Sequence[str], with_ids: bool) -> list[str]:
        texts: list[str] = []
        for part in at.parts:
            if part.part_id not in scope or part.parent in scope:
                continue
            if part.kind == STYLE:
                style = f"<style>\n{part.body.get('css', '')}\n</style>"
                texts.append(f"{part.part_id}\n{style}" if with_ids else style)
            elif part.kind == SLIDE:
                text = slide_text(_saved_slide(at, part).slide, with_ids)
                texts.append(f"{part.part_id}\n{text}" if with_ids else text)
            else:
                tag = _box(part).tag
                texts.append(
                    written(tag.with_attribute("id", part.part_id if with_ids else ""))
                )
        return texts


def _after_style(at: ArtifactAt, after: str) -> str:
    # The style is one of the parts, so the first slide comes after it.
    styles = [part.part_id for part in at.parts if part.kind == STYLE]
    return styles[0] if after == FIRST and styles else after


def _style_draft(css: str) -> PartDraft:
    return PartDraft(kind=STYLE, body={"css": css}, name="Style")


def _slide_draft(slide: Slide) -> PartDraft:
    return PartDraft(
        kind=SLIDE,
        body={"notes": slide.notes},
        words=slide.notes,
        name=slide.name,
        settings={"frame": written(slide.frame)},
        under=tuple(_box_draft(box) for box in slide.boxes),
    )


def _box_draft(box: Box) -> PartDraft:
    # The store can't change a part's kind, and a heading may become a text,
    # so all words are one kind there. The element says which it is.
    return PartDraft(
        kind=box.kind if box.kind in (TABLE, CHART_BOX) else TEXT,
        body={"html": written(box.tag)},
        words=words_of(box.tag),
        settings={"place": box.place},
    )


def _box(part: ArtifactPart) -> Box:
    tag = read_saved(str(part.body.get("html", "")))
    return box_of(tag, str(part.settings.get("place", "")), part.part_id)


def _saved_slide(at: ArtifactAt, part: ArtifactPart) -> _SavedSlide:
    boxes = tuple(each for each in at.parts if each.parent == part.part_id)
    slide = Slide(
        frame=read_saved(str(part.settings.get("frame", ""))),
        boxes=tuple(_box(each) for each in boxes),
        notes=str(part.body.get("notes", "")),
    )
    return _SavedSlide(part, slide, boxes)


def _style_edits(
    at: ArtifactAt, part: ArtifactPart, css: str
) -> tuple[ArtifactEdit, ...]:
    if part.body.get("css") == css:
        return ()
    return (WritePart(part.part_id, at.version, {"css": css}),)


def _box_edits(
    at: ArtifactAt, part: ArtifactPart, box: Box
) -> tuple[ArtifactEdit, ...]:
    draft = _box_draft(box)
    if draft.body == part.body:
        return ()
    return (WritePart(part.part_id, at.version, draft.body, draft.words),)


def _slide_edits(
    at: ArtifactAt, saved: _SavedSlide, slide: Slide, new_id: NewPartId
) -> tuple[ArtifactEdit, ...]:
    part, draft = saved.part, _slide_draft(slide)
    edits: list[ArtifactEdit] = []
    if (draft.name, draft.settings) != (part.name, part.settings):
        edits.append(ShapePart(part.part_id, at.version, draft.name, draft.settings))
    if draft.body != part.body:
        edits.append(WritePart(part.part_id, at.version, draft.body, draft.words))
    before = {each.part_id: each for each in saved.boxes}
    kept = {box.part_id for box in slide.boxes}
    edits += [TakeOutPart(each, at.version) for each in before if each not in kept]
    after = FIRST
    waiting = [each for each in before if each in kept]
    for box in slide.boxes:
        if box.part_id:
            edits += _box_edits(at, before[box.part_id], box)
            if waiting[0] != box.part_id:
                # The parts stand in the order they are read on the slide.
                move = MovePart(box.part_id, at.version, part.part_id, after)
                edits.append(move)
            waiting.remove(box.part_id)
            after = box.part_id
        else:
            new = added((_box_draft(box),), part.part_id, after, new_id)
            edits += new
            after = new[0].part_id
    return tuple(edits)


def _deck_rewritten(
    at: ArtifactAt, text: str, new_id: NewPartId
) -> tuple[ArtifactEdit, ...] | Unreadable:
    deck = read_deck(text)
    if isinstance(deck, NotSlides):
        return Unreadable(deck.wrong)
    styles = [part for part in at.parts if part.kind == STYLE]
    before = [_saved_slide(at, part) for part in at.parts if part.kind == SLIDE]
    edits: list[ArtifactEdit] = []
    if styles:
        edits += _style_edits(at, styles[0], deck.css)
    else:
        edits += added((_style_draft(deck.css),), None, FIRST, new_id)
    pairs = _slide_pairs(deck, before)
    kept = {each.part.part_id for each in pairs if each}
    edits += [
        TakeOutPart(each.part.part_id, at.version)
        for each in before
        if each.part.part_id not in kept
    ]
    after = styles[0].part_id if styles else LAST
    for slide, saved in zip(deck.slides, pairs, strict=True):
        if saved is None:
            new: tuple[AddPart, ...] = added(
                (_slide_draft(slide),), None, after, new_id
            )
            edits += new
            after = new[0].part_id
            continue
        again = read_slide_again(slide_text(slide, with_ids=False), saved.slide)
        if isinstance(again, NotSlides):
            return Unreadable(again.wrong)
        edits += _slide_edits(at, saved, again, new_id)
        after = saved.part.part_id
    return tuple(edits)


def _slide_pairs(
    deck: Deck, before: Sequence[_SavedSlide]
) -> tuple[_SavedSlide | None, ...]:
    # A slide that says the same is the same one, and so is a changed one
    # that stands between the same neighbors.
    pairs: list[_SavedSlide | None] = [None] * len(deck.slides)
    steps = SequenceMatcher(
        None,
        [slide_text(each, with_ids=False) for each in deck.slides],
        [slide_text(each.slide, with_ids=False) for each in before],
        autojunk=False,
    ).get_opcodes()
    for _, a_from, a_to, b_from, b_to in steps:
        for i, old in zip(range(a_from, a_to), before[b_from:b_to], strict=False):
            pairs[i] = old
    return tuple(pairs)
