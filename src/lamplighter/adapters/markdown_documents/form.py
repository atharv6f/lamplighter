"""A document as a model reads and writes it: Markdown, in parts with ids."""

from collections.abc import Sequence
from typing import Final

from lamplighter.adapters.markdown_documents.aligning import edits_between
from lamplighter.adapters.markdown_documents.checks import part_faults
from lamplighter.adapters.markdown_documents.numbers import (
    by_id,
    by_name,
    numbers_gone,
)
from lamplighter.adapters.markdown_documents.reading import (
    DEEPEST_ITEM,
    HEADING,
    ITEM,
    PARAGRAPH,
    is_markdown,
    item_depth,
    item_part,
    read_parts,
    searched,
    unwrapped,
)
from lamplighter.adapters.markdown_documents.runs import plain, saved_runs
from lamplighter.adapters.markdown_documents.writing import (
    together,
    write_parts,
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
    NewPartId,
    PartDraft,
    Place,
    Unreadable,
    added,
)

# The rules for tables, notes, charts and what to say were measured with a
# model on this Mac. Change one only with a new measurement.
HOW_TO: Final = """\
Write a document as Markdown. The user can send it on as it is.

- Start with the title after `# `. Then headings after `## `, short paragraphs, lists.
- A box to tick is a list item that starts with `[ ]` or `[x]`.
- A table is a Markdown table with every row filled in.
- A note is one paragraph that starts with `> [!NOTE]` on its own line, with its \
text on the next lines, each starting with `> `.
- A chart is a block like this one. The names in the first column are what the \
reader sees along the bottom:

```chart
type: line
title: Visitors per day
Day, Visitors
Sat, 120
Sun, 95
```

`type` is line for something over time and bar for things side by side. Plain \
numbers, with no unit and no comma inside.
- A diagram is a block like this one, for steps or links that are hard to follow in \
words. Code places the boxes:

```diagram
title: A parcel that comes in
{"way": "right", "boxes": [{"id": "b1", "text": "Parcel comes in"}, {"id": "b2", \
"text": "Is it damaged?", "shape": "question"}, {"id": "b3", "text": "Send it \
back"}, {"id": "b4", "text": "Put it on the shelf"}], "arrows": [{"from": "b1", \
"to": "b2"}, {"from": "b2", "to": "b3", "text": "yes"}, {"from": "b2", "to": "b4", \
"text": "no"}]}
```

`way` is right for steps in time and down for who belongs under what. A box holds a \
few words, at most about ten. The shape question is for a yes or no question, and \
each arrow out of it says its answer. The shape note is a remark. A box may have a \
`group`, the name of the stage or team it stands in. No pictures and no HTML.
- A number that a sheet in another tab works out is written as a link to it, \
[$1,184](<sheet:Budget!Total>), and then it goes on following the sheet. That is the \
tab's name, "!", and the name of a number above the table or of a column with a total.

Say only what the user, your tools and what you read say. Work out nothing but \
simple sums and differences, and get the direction right: more or less, sooner or \
later, faster or slower. No filler, and no praise that the facts don't give.

Something longer than about three pages: make it with its title and headings alone, \
then write one section at a time with change_artifact."""

# A document up to this long is shown whole. A longer one is a list of its
# sections, so a change in one costs no reading of the others.
MOST_SHOWN = 24_000
_LONG = "It is long, so this is a list. Read a line of it by its id."
_LONGEST_LABEL = 60
_WORDS = {
    "rule": "line",
    "item": "list item",
}


class MarkdownDocuments:
    """The form of a document. An ArtifactForm. It asks no other program."""

    @property
    def type(self) -> ArtifactType:
        """Give the type this form is of."""
        return "document"

    @property
    def how_to(self) -> str:
        """Give what a model is told of how to write a document."""
        return HOW_TO

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the first parts of a document that says `text`."""
        drafts = _some(_read(unwrapped(text), (), others))
        if isinstance(drafts, Unreadable):
            return drafts
        return added(drafts, None, LAST, new_id)

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give a paragraph to type in."""
        return added((PartDraft(PARAGRAPH, {"runs": []}),), None, LAST, new_id)

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give a heading with its section, an item with those under it, or a part."""
        ids = tuple(part.part_id for part in at.parts)
        if part_id is None:
            return ids
        if part_id not in ids:
            return ()
        first = ids.index(part_id)
        return ids[first : _end(at.parts, first)]

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give nothing: two parts of a document can say the same."""
        return ()

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give the parts that go with this one: those a change of it may touch."""
        return self.scope(at, part_id)

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the parts of a scope as Markdown."""
        parts = by_name(_of(at, scope), at.others)
        return together(parts, write_parts(parts))

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        """Give the text with ids, or the sections of a long one."""
        parts = by_name(_of(at, self.scope(at, part_id)), at.others)
        texts = write_parts(parts)
        if sum(map(len, texts)) > MOST_SHOWN and len(parts) > 1:
            return self._listed(at, parts, texts)
        return "\n".join(
            _with_id(part, text) for part, text in zip(parts, texts, strict=True)
        )

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts of a scope say `text`."""
        old = _of(at, scope)
        ids = [part.part_id for part in at.parts]
        first = ids.index(old[0].part_id) if old else 0
        after = ids[first - 1] if first else FIRST
        # What a block of Markdown code says is not the document's own text.
        is_code = bool(old) and is_markdown(str(old[0].body.get("language", "")))
        new = _read(text if is_code else unwrapped(text), old, at.others)
        if isinstance(new, Unreadable):
            return new
        new = _still_an_item(old, _as_deep(new, old[0] if old else None))
        return edits_between(old, new, after, at.version, new_id)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that put what `text` says at a place."""
        drafts = _some(_read(unwrapped(text), (), at.others))
        if isinstance(drafts, Unreadable):
            return drafts
        beside = next((p for p in at.parts if p.part_id == place.beside), None)
        return added(_as_deep(drafts, beside), place.parent, place.after, new_id)

    def arranged(
        self,
        at: ArtifactAt,
        part: ArtifactPart,
        asked: JsonObject,
        new_id: NewPartId,
    ) -> tuple[ArtifactEdit, ...] | None:
        """Give None: nothing in it is laid out by hand."""
        return None

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        """Give the plain word for what a part is."""
        return _WORDS.get(part.kind, part.kind)

    def words(self, part: ArtifactPart) -> str:
        """Give what the part says, for the search."""
        return searched(part.kind, part.body)

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give a part's first words, or what a table, a chart or a diagram is about."""
        (part,) = _of(at, (part_id,))
        words = " ".join(_words(part).split()) or self.word(at, part)
        if len(words) <= _LONGEST_LABEL:
            return words
        return words[: _LONGEST_LABEL - 1].rstrip() + "…"

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what is wrong in its tables, charts, diagrams and sheet's numbers."""
        return (*part_faults(at.parts), *numbers_gone(at.parts, at.others))

    async def results(self, at: ArtifactAt) -> tuple[str, ...]:
        """Give nothing: a document works out nothing."""
        return ()

    def _listed(
        self, at: ArtifactAt, parts: Sequence[ArtifactPart], texts: Sequence[str]
    ) -> str:
        """Give the sections by their headings, and what stands before the first.

        A heading that was asked for by its id gives this list again when its
        section is long, so what is right under it is listed part by part.
        """
        first = next(
            (n for n, p in enumerate(parts) if n and p.kind == HEADING), len(parts)
        )
        lines: list[str] = []
        sizes: list[int | None] = []
        for number, (part, text) in enumerate(zip(parts, texts, strict=True)):
            if part.kind == HEADING:
                lines.append(f"[{part.part_id}] {text}")
                sizes.append(None if number < first - 1 else 0)
            elif number < first:
                words = f"{self.word(at, part)}: {self.label(at, part.part_id)}"
                lines.append(f"[{part.part_id}] {words}")
                sizes.append(len(text))
            else:
                sizes[-1] = (sizes[-1] or 0) + len(text)
        told = [line + _sized(size) for line, size in zip(lines, sizes, strict=True)]
        return "\n".join((_LONG, *told))


def _read(
    text: str, old: Sequence[ArtifactPart], others: Sequence[ArtifactPart]
) -> tuple[PartDraft, ...] | Unreadable:
    drafts = read_parts(text)
    return drafts if isinstance(drafts, Unreadable) else by_id(drafts, old, others)


def _sized(size: int | None) -> str:
    if size is None:
        return ""
    return f" ({size:,} characters)" if size else " (empty)"


def _some(
    drafts: tuple[PartDraft, ...] | Unreadable,
) -> tuple[PartDraft, ...] | Unreadable:
    return drafts or Unreadable(("The text says nothing.",))


def _of(at: ArtifactAt, scope: Sequence[str]) -> list[ArtifactPart]:
    wanted = set(scope)
    return [part for part in at.parts if part.part_id in wanted]


def _end(parts: Sequence[ArtifactPart], first: int) -> int:
    """Give the place after the last part that belongs to the one at `first`."""
    part = parts[first]
    if _is_title(parts, first):
        return first + 1
    for at in range(first + 1, len(parts)):
        if not _is_under(parts[at], part):
            return at
    return len(parts)


def _is_title(parts: Sequence[ArtifactPart], at: int) -> bool:
    # The title is the first heading, and the only one so high. A date or a
    # name may stand above it. Were the whole document its section, a change of
    # the title would write everything anew.
    headings = [p for p in parts if p.kind == HEADING]
    tops = [p for p in headings if _level(p) == 1]
    return tops == [parts[at]] and headings[0] == parts[at]


def _is_under(part: ArtifactPart, top: ArtifactPart) -> bool:
    if top.kind == HEADING:
        return part.kind != HEADING or _level(part) > _level(top)
    both = part.kind == top.kind == ITEM
    return both and item_depth(part.settings) > item_depth(top.settings)


def _level(part: ArtifactPart) -> int:
    level = part.settings["level"]
    return level if isinstance(level, int) else 1


def _with_id(part: ArtifactPart, text: str) -> str:
    # What starts a line of its own in Markdown stays at the start of a line.
    between = " " if "\n" not in text else "\n"
    return f"[{part.part_id}]{between}{text}"


def _words(part: ArtifactPart) -> str:
    match part.kind:
        case "table":
            columns = part.body["columns"]
            names = columns if isinstance(columns, list | tuple) else ()
            return ", ".join(plain(saved_runs(each)) for each in names)
        case "chart" | "diagram":
            return str(part.body.get("title", ""))
        case "code":
            return str(part.body["text"])
        case "rule":
            return ""
        case _:
            return plain(saved_runs(part.body["runs"]))


def _as_deep(
    drafts: Sequence[PartDraft], beside: ArtifactPart | None
) -> tuple[PartDraft, ...]:
    """Set the items of a text in as deep as the item they go in place of or after.

    A lower item is written with no space before it, as a list by itself is.
    """
    base = item_depth(beside.settings) if beside and beside.kind == ITEM else 0
    if not base or not drafts or drafts[0].kind != ITEM:
        return tuple(drafts)
    return tuple(_deeper(draft, base) for draft in drafts)


def _deeper(draft: PartDraft, by: int) -> PartDraft:
    if draft.kind != ITEM:
        return draft
    depth = min(item_depth(draft.settings) + by, DEEPEST_ITEM)
    return PartDraft(
        ITEM, draft.body, draft.words, settings={**draft.settings, "depth": depth}
    )


def _still_an_item(
    old: Sequence[ArtifactPart], new: Sequence[PartDraft]
) -> tuple[PartDraft, ...]:
    """Keep one item an item when its new text was written without the mark.

    A model that writes one item anew often leaves the mark out.
    """
    if not (len(old) == len(new) == 1 and old[0].kind == ITEM):
        return tuple(new)
    if new[0].kind != PARAGRAPH:
        return tuple(new)
    written = item_part(saved_runs(new[0].body["runs"]), old[0].settings)
    if "done" in old[0].body and "done" not in written.body:
        body = {**written.body, "done": old[0].body["done"]}
        return (PartDraft(ITEM, body, written.words, settings=written.settings),)
    return (written,)
