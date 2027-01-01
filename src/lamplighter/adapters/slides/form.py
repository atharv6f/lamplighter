"""Slides as an artifact: one style, and a part for each slide and each box on it."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.adapters.slides.by_hand import (
    read_by_hand,
    with_block_style,
    with_style,
)
from lamplighter.adapters.slides.how_to import HOW_TO, told
from lamplighter.adapters.slides.slide_css import css_faults, turned
from lamplighter.adapters.slides.slide_pairs import paired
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
    matched,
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
    read_added_rules,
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
    JsonObject,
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


_BLANK = "<style></style><section><h1>Title</h1></section>"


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

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the style and the slides the text makes."""
        deck = read_deck(text)
        if isinstance(deck, NotSlides):
            return Unreadable(deck.wrong)
        slides = (_slide_draft(each) for each in deck.slides)
        return added((_style_draft(deck.css), *slides), None, LAST, new_id)

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give one slide with a title to write over."""
        deck = read_deck(_BLANK)
        assert not isinstance(deck, NotSlides), "The first slide can't be read."
        slides = (_slide_draft(each) for each in deck.slides)
        return added((_style_draft(deck.css), *slides), None, LAST, new_id)

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give a slide with its boxes, one box, the style, or everything."""
        return tuple(
            part.part_id
            for part in at.parts
            if part_id is None or part_id in (part.part_id, part.parent)
        )

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give nothing: a slide and its boxes have no names but their ids."""
        return ()

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give the parts that go with this one: those a change of it may touch."""
        return self.scope(at, part_id)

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
            f"{part.part_id} {self.word(at, part)}: {self.label(at, part.part_id)}"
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
            # Rules have one place in a deck, wherever a model says to add them.
            rules = read_added_rules(text)
            if isinstance(rules, NotSlides):
                return Unreadable(rules.wrong)
            if rules is not None:
                return _with_rules(at, rules)
            more = read_slides(text, self.written(at, self.scope(at, None)))
            if isinstance(more, NotSlides):
                return Unreadable(more.wrong)
            drafts = [_slide_draft(each) for each in more.slides]
            after = _front(at) if place.after == FIRST else place.after
            styled = _with_rules(at, more.css) if more.css else ()
            return (*styled, *added(drafts, None, after, new_id))
        for part in at.parts:
            if part.part_id == place.parent and part.kind == SLIDE:
                saved = _saved_slide(at, part)
                slide = read_slide_with(text, saved.slide, place.after)
                if isinstance(slide, NotSlides):
                    return Unreadable(slide.wrong)
                return _slide_edits(at, saved, slide, new_id)
        return Unreadable(("Only a slide holds boxes. Name a slide to add one to.",))

    def arranged(
        self,
        at: ArtifactAt,
        part: ArtifactPart,
        asked: JsonObject,
        new_id: NewPartId,
    ) -> tuple[ArtifactEdit, ...] | None:
        """Give the edits for a box, or a card round some, changed with the mouse."""
        hand, slide = read_by_hand(asked), _parent_of(at, part)
        if hand is None or slide is None:
            return None
        if hand.up == 0:
            before = _box(part)
            box = replace(before, tag=with_style(before.tag, hand.style))
            return _box_edits(at, part, box)
        saved = _saved_slide(at, slide)
        frame = with_block_style(
            saved.slide.frame,
            _box(part).place,
            hand,
            {box.place: box.part_id for box in saved.slide.boxes},
        )
        if frame is None:
            return None
        settings = {**slide.settings, "frame": written(frame)}
        if settings == slide.settings:
            return ()
        return (ShapePart(slide.part_id, at.version, slide.name, settings),)

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        """Give the plain word for a part: slide, style, or what the box is."""
        return part.kind if part.kind in (STYLE, SLIDE) else _box(part).kind

    def words(self, part: ArtifactPart) -> str:
        """Give what the part says, for the search."""
        if part.kind == STYLE:
            return ""
        notes = part.body.get("notes")
        return str(notes) if part.kind == SLIDE else words_of(_box(part).tag)

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give a slide's number and heading, or a box's first words."""
        numbers = [part.part_id for part in at.parts if part.kind == SLIDE]
        for part in at.parts:
            if part.part_id != part_id:
                continue
            if part.kind == SLIDE:
                # A heading may have been changed by itself since the slide was.
                name = _saved_slide(at, part).slide.name
                return f"{numbers.index(part_id) + 1}. {name}"
            return (
                part.name if part.kind == STYLE else one_line(words_of(_box(part).tag))
            )
        return ""

    async def results(self, at: ArtifactAt) -> tuple[str, ...]:
        """Give nothing: slides work out nothing."""
        return ()

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what code can tell from the parts, then from the slides as shown."""
        found: list[str] = []
        for part in at.parts:
            if part.kind == STYLE:
                css = str(part.body.get("css", ""))
                found += [f"{part.part_id}: {each}" for each in css_faults(css)]
                continue
            if part.kind == SLIDE:
                styled = read_saved(str(part.settings.get("frame", "")))
            else:
                box = _box(part)
                styled = box.tag
                found += [f"{part.part_id}: {each}" for each in box_faults(box)]
            css = "; ".join(each.get("style") for each in styled.every())
            found += [f"{part.part_id}: {each}" for each in turned(css)]
        laid_out = await self.layout.lay_out(at.head.artifact_id, at.version, at.tab)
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


def _front(at: ArtifactAt) -> str:
    # The style is one of the parts, so the first slide comes after it. A slide
    # that was moved to the front may stand before it.
    first = next(iter(at.parts), None)
    return first.part_id if first and first.kind == STYLE else FIRST


def _parent_of(at: ArtifactAt, box: ArtifactPart) -> ArtifactPart | None:
    # Only a box on a slide has one: a slide and the style stand at the top.
    return next((each for each in at.parts if each.part_id == box.parent), None)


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


def _with_rules(at: ArtifactAt, rules: str) -> tuple[ArtifactEdit, ...]:
    # Every deck has a style: one written without gets an empty one.
    style = next(part for part in at.parts if part.kind == STYLE)
    css = f"{style.body.get('css', '')}\n{rules}".strip()
    return _style_edits(at, style, css)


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


def _place_edits(
    at: ArtifactAt, part: ArtifactPart, box: Box
) -> tuple[ArtifactEdit, ...]:
    settings = _box_draft(box).settings
    if settings == part.settings:
        return ()
    return (ShapePart(part.part_id, at.version, part.name, settings),)


def _slide_edits(
    at: ArtifactAt, saved: _SavedSlide, slide: Slide, new_id: NewPartId
) -> tuple[ArtifactEdit, ...]:
    if slide_text(slide, with_ids=True) == slide_text(saved.slide, with_ids=True):
        # Its frame may hold a place whose box is gone, which nobody sees.
        return ()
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
            edits += _place_edits(at, before[box.part_id], box)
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
    after = _front(at)
    if styles:
        edits += _style_edits(at, styles[0], deck.css)
    else:
        style = added((_style_draft(deck.css),), None, FIRST, new_id)
        edits += style
        after = style[0].part_id
    pairs = _slide_pairs(deck, before)
    kept = {each.part.part_id for each in pairs if each}
    edits += [
        TakeOutPart(each.part.part_id, at.version)
        for each in before
        if each.part.part_id not in kept
    ]
    waiting = [each.part.part_id for each in before if each.part.part_id in kept]
    for slide, saved in zip(deck.slides, pairs, strict=True):
        if saved is None:
            new: tuple[AddPart, ...] = added(
                (_slide_draft(slide),), None, after, new_id
            )
            edits += new
            after = new[0].part_id
            continue
        edits += _slide_edits(at, saved, matched(slide, saved.slide), new_id)
        part_id = saved.part.part_id
        if waiting[0] != part_id:
            edits.append(MovePart(part_id, at.version, None, after))
        waiting.remove(part_id)
        after = part_id
    return tuple(edits)


def _slide_pairs(
    deck: Deck, before: Sequence[_SavedSlide]
) -> tuple[_SavedSlide | None, ...]:
    # Most of the boxes with an id say which slide it was.
    slide_of = {
        box.part_id: at for at, each in enumerate(before) for box in each.slide.boxes
    }
    known: dict[int, int] = {}
    for new, slide in enumerate(deck.slides):
        votes = Counter(
            slide_of[box.part_id] for box in slide.boxes if box.part_id in slide_of
        )
        for old, _ in votes.most_common(1):
            if old not in known.values():
                known[new] = old
    pairs = paired(
        [slide_text(each, with_ids=False) for each in deck.slides],
        [slide_text(each.slide, with_ids=False) for each in before],
        known,
        lambda new, old: True,
    )
    return tuple(
        before[pairs[at]] if at in pairs else None for at in range(len(deck.slides))
    )
