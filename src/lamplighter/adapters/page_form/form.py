"""A page as an artifact: one part, which holds the whole HTML file."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lamplighter.adapters.page_form.how_to import HOW_TO, told
from lamplighter.adapters.page_form.page_piece import can_be_added_to, is_whole_piece
from lamplighter.adapters.page_form.page_text import AskedTable, read_page
from lamplighter.core.page_rows import (
    PAGE,
    ROW_ID,
    SHEET_SETTING,
    cells_refused,
    may_hold_rows,
    sheet_named,
)
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_beside import tables_of
from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactLibrary,
    ArtifactPart,
    ArtifactType,
    Failure,
    JsonObject,
    NewPartId,
    PageFault,
    PageTrial,
    PartDraft,
    Place,
    ShapePart,
    Unreadable,
    WritePart,
    added,
    is_artifact_id,
)

# A model has to read a page whole to change it, and an answer to it holds no
# more than 48,000 characters.
MOST_PAGE_CHARS = 45_000
_MOST_LABEL_CHARS = 100
# A model often puts a file between the marks for code in a chat.
_FENCED = re.compile(r"\s*```[a-z]*\n(.*?)\n?```\s*", re.DOTALL)

_BLANK = "<main></main>"
# What only a whole file has. A page may be saved without them.
_WHOLE_FILE = re.compile(r"<(?:!doctype|html)\b", re.IGNORECASE)

_END = re.compile(r"(?:</body\s*>\s*)?(?:</html\s*>\s*)?\Z", re.IGNORECASE)

_ONLY_A_PIECE = (
    "That is only a piece of the page, and it would stand in place of all of it."
    " Send the whole page, from its first line to its last."
)
_ONE_PART = (
    "A page is one part, and add puts whole HTML elements at its end. To put something"
    " elsewhere or change its style, use replace with words that are there, or write"
    " the whole page."
)


@dataclass(frozen=True)
class PageForm:
    """The form of the type page.

    `library` tells whether the sheet a page names is there. `trial` opens a
    page to check it. `broken` gives what went wrong in a version of a page
    while it was used.
    """

    library: ArtifactLibrary
    trial: PageTrial
    broken: Callable[[str, int, str | None], tuple[PageFault, ...]]

    @property
    def type(self) -> ArtifactType:
        """The type this form is of."""
        return "page"

    @property
    def how_to(self) -> str:
        """What a model is told of how to write a page."""
        return HOW_TO

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the one part of a new page."""
        draft = _draft(text)
        if isinstance(draft, Unreadable):
            return draft
        return added((draft,), None, LAST, new_id)

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give a page with nothing on it."""
        return added((PartDraft(PAGE, {"html": _BLANK}),), None, LAST, new_id)

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give the page, whether it is asked for by its id or as a whole."""
        return tuple(
            part.part_id for part in at.parts if part_id in (None, part.part_id)
        )

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give nothing: the one part of a page has no other name."""
        return ()

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give nothing: the one part of a page can't go."""
        return ()

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the page's HTML as it was written."""
        return "\n".join(_html(part) for part in at.parts if part.part_id in scope)

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        """Give the page's HTML after its id, and what broke while it was used."""
        said: list[str] = []
        for part in at.parts:
            html = _html(part)
            said.append(f"{part.part_id}\n{html}")
            broken = self.broken(at.head.artifact_id, at.version, at.tab)
            if broken:
                lines = "\n".join(told(each, html, "it was used") for each in broken)
                said.append(f"While the user had it open, this went wrong:\n{lines}")
        return "\n\n".join(said)

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the page say `text`.

        A piece of a page that is a whole file is refused.
        """
        draft = _draft(text)
        if isinstance(draft, Unreadable):
            return draft
        edits: list[ArtifactEdit] = []
        for part in at.parts:
            if part.part_id not in scope:
                continue
            if _is_piece(str(draft.body["html"]), _html(part)):
                return Unreadable((_ONLY_A_PIECE,))
            if draft.body != part.body:
                edits.append(
                    WritePart(part.part_id, at.version, draft.body, draft.words)
                )
            if draft.settings != part.settings:
                edits.append(
                    ShapePart(part.part_id, at.version, part.name, draft.settings)
                )
        return tuple(edits)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Put a piece of HTML at the end of the page, its only clear place."""
        fenced = _FENCED.fullmatch(text)
        piece = text if fenced is None else fenced[1]
        # A model often closes the page after its piece. The page does that itself.
        piece = _END.sub("", piece.rstrip()).strip()
        (part,) = at.parts
        html = _html(part)
        ends = _END.search(html)
        here = len(html) if ends is None else ends.start()
        if (
            place.after == FIRST
            or len(piece) > MOST_PAGE_CHARS
            or not is_whole_piece(piece)
            or not can_be_added_to(html[:here])
        ):
            return Unreadable((_ONE_PART,))
        whole = f"{html[:here].rstrip()}\n{piece}\n{html[here:]}".rstrip()
        return await self.rewrite(at, (part.part_id,), whole, new_id)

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
        """Give the plain word for the part."""
        return "page"

    def words(self, part: ArtifactPart) -> str:
        """Give what the part says, for the search."""
        return read_page(_html(part)).words

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give the title in the page's own text, or that it is the page."""
        for part in at.parts:
            if part.part_id == part_id:
                return read_page(_html(part)).title[:_MOST_LABEL_CHARS] or "The page"
        return ""

    async def results(self, at: ArtifactAt) -> tuple[str, ...]:
        """Give nothing: a page's own script works its numbers out as it is shown."""
        return ()

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what the text alone tells, then what goes wrong as the page opens."""
        found: list[str] = []
        html = self.written(at, self.scope(at, None))
        page = read_page(html)
        found += page.wrong
        rows = await self._rows_faults(at, page.asks, page.tables)
        if isinstance(rows, Failure):
            return rows
        found += rows
        tried = await self.trial.try_out(at.head.artifact_id, at.version, at.tab)
        if isinstance(tried, Failure):
            # What is known to be wrong is worth more than "not checked".
            return tuple(found) if found else tried
        found += [told(each, html, "it opens") for each in tried]
        return tuple(found)

    async def _rows_faults(
        self, at: ArtifactAt, asks: bool, tables: Sequence[AskedTable]
    ) -> list[str] | Failure:
        sheet_id = sheet_named(at.parts)
        if sheet_id is None:
            return [_NAMES_NONE] if asks else []
        sheet = await self.library.get(sheet_id)
        if isinstance(sheet, Failure):
            return sheet
        # A private sheet is told of in the words for one that is not there.
        if sheet is None or not may_hold_rows(at.head, sheet):
            return [_NO_SHEET.format(id=sheet_id)]
        # The answer to a page that holds nothing from outside is taken as clean.
        # So it can't say a name that came from outside in the sheet.
        may_say = at.head.outside or not sheet.head.outside
        return _tables_wrong(tables_of(sheet), tables, may_say)


_NAMES_NONE = (
    "The page asks for rows and names no sheet. Put this in its head, with the"
    ' id of the sheet: <meta name="rows" content="a-0123456789ab">.'
)
_NO_SHEET = (
    "No sheet has the id {id}, which the page names for its rows. Make the sheet"
    " first, or find it with find_artifacts."
)
_READ_NAMES = "Read the sheet for its names."
_WRONG_COLUMN = "A column it names isn't there, or is worked out."
_COLUMN_IS_ID = (
    f"The sheet has a column named {ROW_ID}, and a page finds the row's own id under"
    " that name. Give the column another name."
)


def _tables_wrong(
    there: Sequence[SheetTable], asked: Sequence[AskedTable], may_say: bool
) -> list[str]:
    tables = {table.name: table for table in reversed(there)}
    listed = ", ".join(f'"{table.name}"' for table in there)
    has = f"It has {listed}." if may_say else _READ_NAMES
    wrong: list[str] = []
    for each in asked:
        table = tables.get(each.name)
        if table is None:
            wrong.append(
                f'Line {each.line}: the sheet has no table "{each.name[:80]}". {has}'
            )
        elif each.columns and (
            refused := cells_refused(table, dict.fromkeys(each.columns))
        ):
            why = refused.why if may_say else f"{_WRONG_COLUMN} {_READ_NAMES}"
            wrong.append(f"Line {each.line}: this can't be saved. {why}")
    if any(column.name == ROW_ID for table in there for column in table.columns):
        wrong.append(_COLUMN_IS_ID)
    return wrong


def _html(part: ArtifactPart) -> str:
    return str(part.body.get("html", ""))


def _is_piece(html: str, now: str) -> bool:
    # A model that is asked to change one thing in a page may send that thing alone.
    return bool(_WHOLE_FILE.search(now)) and not _WHOLE_FILE.search(html)


def _draft(text: str) -> PartDraft | Unreadable:
    fenced = _FENCED.fullmatch(text)
    html = text if fenced is None else fenced[1]
    # Before it is looked at: a text ten times as long can take that seconds, and
    # the service does nothing else meanwhile.
    if len(html) > MOST_PAGE_CHARS:
        return Unreadable(
            (
                f"The page has {len(html):,} characters, and {MOST_PAGE_CHARS:,} is"
                " the most. Leave records out of it: they go in a sheet.",
            )
        )
    page = read_page(html)
    if page.elements == 0:
        return Unreadable(("That is no HTML.", HOW_TO))
    if len(page.named) > 1:
        return Unreadable(("A page has one tag for its rows, and names one sheet.",))
    if page.named and not is_artifact_id(page.named[0]):
        return Unreadable(
            (
                f'The tag for rows says "{page.named[0][:80]}". It must be the id of'
                " a sheet, a- and 12 letters or digits.",
            )
        )
    return PartDraft(
        kind=PAGE,
        body={"html": html},
        words=page.words,
        settings={SHEET_SETTING: page.named[0]} if page.named else {},
    )
