"""What the app asks of an artifact with tabs: changes, typing, values and files."""

import base64
import dataclasses
import io
import json
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import docx
import openpyxl
import pytest
from pptx import Presentation

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.app_diagram_layout import AppDiagramLayout
from lamplighter.adapters.markdown_documents import DocumentTyping, MarkdownDocuments
from lamplighter.adapters.powerpoint import PowerPointFile
from lamplighter.adapters.slides import SlidesForm
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.adapters.word_documents import WordDocuments
from lamplighter.adapters.xlsx_workbooks import XlsxWorkbooks
from lamplighter.app.link import OwnParts
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts, artifact_change
from lamplighter.app.link.artifact_files import FileMakers, artifact_file
from lamplighter.app.link.artifacts import ArtifactParts, artifact_get
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.document_typing import TypingParts, document_type
from lamplighter.app.link.pages import page_broke, page_rows, page_save
from lamplighter.app.link.sheets import SheetParts, sheet_behind, sheet_values
from lamplighter.app.link.wire_artifact_files import WordSource
from lamplighter.app.page_files import PageFiles
from lamplighter.app.readers import ArtifactReader
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.app.slides_files import SlidesFiles
from lamplighter.core import artifact_parts
from lamplighter.core.artifact_changes import part_ids
from lamplighter.core.artifact_tabs import tab_view, tabs_of
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.ports import (
    ArtifactAt,
    Failure,
    LaidOutSlide,
    LaidOutSlides,
    PageFault,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactChangeAsked,
    ArtifactChangeParams,
    ArtifactChangeReturns,
    ArtifactFile,
    ArtifactFileParams,
    ArtifactFileReturns,
    ArtifactGetParams,
    ArtifactGetReturns,
    DocumentRun,
    DocumentTyped,
    DocumentTypeParams,
    DocumentTypeReturns,
    PageBrokeParams,
    PageRowsParams,
    PageRowsReturns,
    PageSaveParams,
    SheetBehindParams,
    SheetValuesParams,
    SheetValuesReturns,
)
from tests.artifact_kit import ARTIFACT, World, new, open_world, part_id
from tests.link.test_notices import context_of
from tests.page_kit import SHEETS, page_form
from tests.slides.kit import MadeUpLayout
from tests.sqlite.helpers import run
from tests.things_kit import things_with

CALCULATOR = SHEETS.calculator
DOCUMENTS = MarkdownDocuments()
COSTS = json.dumps(
    {
        "name": "Money",
        "columns": [
            {"name": "What", "key": True},
            {"name": "Price", "type": "number", "total": "=SUM([Price])"},
        ],
        "rows": [{"What": "Train", "Price": 40}, {"What": "Food", "Price": 5}],
    }
)
DECK = "<section><h1>{}</h1><aside>{}</aside></section>"
LOG = f'<meta name="rows" content="{ARTIFACT}"><h1>Prices</h1>'


@dataclass
class OneBySlide:
    """Lays every slide of a tab out as an empty one, and notes which tab it was."""

    world: World
    asked: list[str | None] = field(default_factory=list[str | None])

    async def lay_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> LaidOutSlides | Failure:
        self.asked.append(tab)
        at = await self.world.library.get_at(artifact_id, version)
        assert isinstance(at, ArtifactAt)
        return LaidOutSlides(
            tuple(
                LaidOutSlide(part.part_id, "ffffff", (), ())
                for part in at.parts
                if part.kind == "slide" and part.parent == tab
            )
        )


async def no_places(artifact_id: str, version: int, tab: str | None) -> Failure:
    raise AssertionError("no diagram is in these documents")


@dataclass
class Kit:
    """An artifact with tabs of every type, and the link that reads it."""

    world: World
    context: LinkContext
    presses: int = 0

    def change(self, *changes: ArtifactChangeAsked) -> object:
        self.presses += 1
        params = ArtifactChangeParams(
            artifact=ARTIFACT,
            version=self.world.now().version,
            changes=changes,
            request_id=f"request-{self.presses}",
        )
        return done(run(artifact_change(self.context, params, "mac")))

    def saved(self, *changes: ArtifactChangeAsked) -> None:
        found = self.change(*changes)
        assert isinstance(found, ArtifactChangeReturns), found

    def tab(self, name: str) -> str:
        tabs = tabs_of(self.world.now())
        return next(tab.part_id for tab in tabs if tab.name == name)

    def names(self) -> list[str]:
        return [tab.name for tab in tabs_of(self.world.now())]

    def held(self, name: str) -> ArtifactAt:
        now = self.world.now()
        return tab_view(now, next(tab for tab in tabs_of(now) if tab.name == name))

    def file(self, as_: ArtifactFile, tab: str | None = None) -> tuple[str, bytes]:
        params = ArtifactFileParams(artifact=ARTIFACT, as_=as_, tab=tab)
        found = run(artifact_file(self.context, params))
        assert isinstance(found, ArtifactFileReturns), found
        return found.name, base64.b64decode(found.base64)


def done(plan: object) -> object:
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def reason(found: object) -> str:
    assert isinstance(found, Refusal), found
    return found.reason


def add(kind: Any, name: str, text: str | None = None) -> ArtifactChangeAsked:
    return ArtifactChangeAsked(kind="add_tab", type=kind, name=name, text=text)


@pytest.fixture
def kit(tmp_path: Path) -> Iterator[Kit]:
    world = open_world(tmp_path)
    parts = DOCUMENTS.read("# Trip\n\nWe leave on Friday.", part_ids(part_id))
    assert isinstance(parts, tuple)
    made = dataclasses.replace(new(*parts), type="document", title="Trip")
    assert not isinstance(run(world.store.make(made)), Failure)
    opened = Kit(world, context(world))
    opened.saved(
        add("sheet", "Costs", COSTS),
        add("slides", "Talk", DECK.format("Hello", "Wave.")),
        add("page", "Prices", LOG),
        add("document", "Packing", "Bring water."),
        add("slides", "Extra", DECK.format("More", "")),
        add("whiteboard", "Route"),
    )
    yield opened
    world.connection.close()


def context(world: World) -> LinkContext:
    pages = page_form(world.library)
    excel = ExcelMaker(CALCULATOR, XlsxWorkbooks())
    changes = artifact_parts.ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {
            "document": DOCUMENTS,
            "sheet": SHEETS,
            "slides": SlidesForm(MadeUpLayout()),
            "page": pages,
            "whiteboard": WhiteboardForm(),
        },
        FakeWorkbookReader(),
        FakeWordReader(),
        excel,
    )
    sheets = SheetFiles(excel)
    word = WordSource(WordDocuments(), AppDiagramLayout(no_places))
    slides = SlidesFiles(OneBySlide(world), PowerPointFile())
    makers = FileMakers(
        {
            ("document", "word"): word.word,
            ("sheet", "excel"): sheets.excel,
            ("sheet", "csv"): sheets.csv,
            ("slides", "powerpoint"): slides.powerpoint,
            ("page", "web_page"): PageFiles(world.library, CALCULATOR).web_page,
        }
    )
    own = OwnParts(
        [
            things_with({"artifact": ArtifactReader(world.library)}),
            ArtifactParts(world.library),
            ChangeParts(changes),
            SheetParts(CALCULATOR),
            TypingParts(DocumentTyping()),
            makers,
        ]
    )
    log = SqliteEventLog(world.connection, {}, 200_000)
    return dataclasses.replace(context_of(log), own=own)


# --- tabs


def test_the_app_adds_names_copies_moves_and_deletes_a_tab(kit: Kit) -> None:
    assert kit.names() == [
        *("Document", "Costs", "Talk", "Prices", "Packing", "Extra", "Route")
    ]
    kit.saved(ArtifactChangeAsked(kind="name_tab", part=kit.tab("Document"), name="A"))
    kit.saved(ArtifactChangeAsked(kind="copy_tab", part=kit.tab("Costs")))
    kit.saved(ArtifactChangeAsked(kind="remove", part=kit.tab("Extra")))
    move = ArtifactChangeAsked(kind="move", part=kit.tab("Route"), before=kit.tab("A"))
    kit.saved(move)
    assert kit.names() == [
        *("Route", "A", "Costs", "Costs 2", "Talk", "Prices", "Packing")
    ]
    twice = ArtifactChangeAsked(kind="name_tab", part=kit.tab("Talk"), name="costs")
    assert reason(kit.change(twice)) == "bad_change"


def got(kit: Kit, tab: str | None, version: int | None = None) -> ArtifactGetReturns:
    params = ArtifactGetParams(artifact=ARTIFACT, tab=tab, version=version)
    found = run(artifact_get(kit.context, params))
    assert isinstance(found, ArtifactGetReturns), found
    return found


def test_an_artifact_is_read_one_tab_at_a_time(kit: Kit) -> None:
    packing = kit.tab("Packing")
    found = got(kit, packing)
    assert (found.artifact.type, found.tab) == ("document", packing)
    assert [(tab.name, tab.type) for tab in found.tabs][:3] == [
        ("Document", "document"),
        ("Costs", "sheet"),
        ("Talk", "slides"),
    ]
    (part,) = json.loads(found.parts)
    assert (part["kind"], part["parent"]) == ("paragraph", None)
    first = kit.tab("Document")
    assert got(kit, None).tab == got(kit, part_id(999)).tab == first
    kit.saved(ArtifactChangeAsked(kind="remove", part=packing))
    assert got(kit, packing).tab == first
    # Before the second tab was added there were none.
    alone = got(kit, first, version=1)
    assert (alone.tabs, alone.tab, len(json.loads(alone.parts))) == ((), None, 2)


# --- typing


def typed(kit: Kit, tab: str | None) -> object:
    params = DocumentTypeParams(
        artifact=ARTIFACT,
        version=kit.world.now().version,
        tab=tab,
        typed=(DocumentTyped(kind="add", runs=(DocumentRun(text="First."),)),),
        request_id="typing-1",
    )
    return done(run(document_type(kit.context, params, "mac")))


def test_what_is_typed_in_a_document_stays_in_its_tab(kit: Kit) -> None:
    assert isinstance(typed(kit, kit.tab("Packing")), DocumentTypeReturns)
    view = kit.held("Packing")
    said = DOCUMENTS.written(view, DOCUMENTS.scope(view, None))
    assert said.split() == ["First.", "Bring", "water."]
    assert len(kit.held("Document").parts) == 2


def test_typing_needs_the_tab_of_a_document(kit: Kit) -> None:
    assert reason(typed(kit, None)) == "no_such"
    assert reason(typed(kit, part_id(1))) == "no_such"
    assert reason(typed(kit, kit.tab("Costs"))) == "bad_request"


# --- sheets


def values(kit: Kit, tab: str | None) -> object:
    params = SheetValuesParams(artifact=ARTIFACT, tab=tab)
    return run(sheet_values(kit.context, params))


def test_the_values_are_those_of_one_tab(kit: Kit) -> None:
    kit.saved(ArtifactChangeAsked(kind="copy_tab", part=kit.tab("Costs"), name="Copy"))
    row = kit.held("Copy").parts[-1].part_id
    kit.saved(ArtifactChangeAsked(kind="write", part=row, text='{"Price": 6}'))
    totals: list[str] = []
    for name in ("Costs", "Copy"):
        found = values(kit, kit.tab(name))
        assert isinstance(found, SheetValuesReturns), found
        (table,) = json.loads(found.tables)
        totals.append(table["columns"][1]["total"]["text"])
    assert totals == ["45", "46"]
    assert reason(values(kit, None)) == "no_such"
    assert reason(values(kit, kit.tab("Talk"))) == "no_such"


def test_what_is_behind_a_total_is_found_in_whichever_tab_it_is(kit: Kit) -> None:
    price = next(p for p in kit.held("Costs").parts if p.name == "Price")
    params = SheetBehindParams(artifact=ARTIFACT, part=price.part_id)
    found = run(sheet_behind(kit.context, params))
    assert not isinstance(found, Refusal | Failure)
    assert found.shown == "45"
    assert (found.tab, found.other_tabs) == (kit.tab("Costs"), ())


def test_a_number_says_which_other_tabs_have_the_rows_it_counts(kit: Kit) -> None:
    plan = {"name": "Plan", "columns": [{"name": "What", "key": True}]}
    spent = {"name": "Spent", "formula": "=SUM([Costs!Price])"}
    kit.saved(add("sheet", "Budget", json.dumps({**plan, "numbers": [spent]})))
    number = next(p for p in kit.held("Budget").parts if p.kind == "number")
    params = SheetBehindParams(artifact=ARTIFACT, part=number.part_id)
    found = run(sheet_behind(kit.context, params))
    assert not isinstance(found, Refusal | Failure)
    assert (found.tab, found.other_tabs) == (kit.tab("Budget"), (kit.tab("Costs"),))
    assert found.parts[0].words == "Total of Price in Costs"


# --- pages


def test_a_page_reads_and_saves_the_rows_of_a_sheet_in_another_tab(kit: Kit) -> None:
    page = kit.tab("Prices")

    def rows() -> Any:
        params = PageRowsParams(page=ARTIFACT, tab=page)
        found = run(page_rows(kit.context, params))
        assert isinstance(found, PageRowsReturns), found
        return json.loads(found.tables)["Money"]

    assert [row["Price"] for row in rows()] == [40, 5]
    params = PageSaveParams(
        page=ARTIFACT,
        tab=page,
        version=kit.world.now().version,
        kind="add",
        table="Money",
        cells='{"What": "Boat", "Price": 12}',
        request_id="save-1",
    )
    found = done(run(page_save(kit.context, params, "mac")))
    assert not isinstance(found, Refusal | Failure), found
    assert [row["What"] for row in rows()] == ["Train", "Food", "Boat"]
    assert len(kit.held("Document").parts) == 2
    without = run(page_rows(kit.context, PageRowsParams(page=ARTIFACT)))
    assert reason(without) == "no_such"


def test_how_a_page_broke_is_kept_for_its_tab_alone(kit: Kit) -> None:
    kit.saved(ArtifactChangeAsked(kind="copy_tab", part=kit.tab("Prices"), name="Two"))
    version = kit.world.now().version
    params = PageBrokeParams(
        page=ARTIFACT,
        tab=kit.tab("Two"),
        version=version,
        kind="stopped",
        line=3,
        error="Error",
        request_id="broke-1",
    )
    assert not isinstance(done(run(page_broke(kit.context, params, "mac"))), Refusal)
    kept = kit.context.own.get(ChangeParts).artifacts.page_breaks
    assert kept.of(ARTIFACT, version, kit.tab("Two")) == (
        PageFault("stopped", 3, "Error"),
    )
    assert kept.of(ARTIFACT, version, kit.tab("Prices")) == ()


# --- files


def test_a_word_file_has_each_document_under_its_tabs_name(kit: Kit) -> None:
    name, data = kit.file("word")
    assert name == "Trip.docx"
    paragraphs: list[Any] = [*docx.Document(io.BytesIO(data)).paragraphs]
    assert [each.text for each in paragraphs] == [
        *("Document", "Trip", "We leave on Friday.", "Packing", "Bring water.")
    ]
    starts = [
        each.text for each in paragraphs if each.paragraph_format.page_break_before
    ]
    assert starts == ["Packing"]


def test_a_file_of_one_tab_has_that_alone_and_its_name(kit: Kit) -> None:
    name, data = kit.file("word", kit.tab("Packing"))
    assert name == "Trip - Packing.docx"
    paragraphs = docx.Document(io.BytesIO(data)).paragraphs
    assert [each.text for each in paragraphs] == ["Bring water."]
    for tab, as_ in ((kit.tab("Packing"), "excel"), (part_id(1), "word")):
        params = ArtifactFileParams(artifact=ARTIFACT, as_=as_, tab=tab)  # type: ignore[arg-type]
        assert reason(run(artifact_file(kit.context, params))) == "no_such"


def test_an_excel_file_has_a_tab_for_each_sheet_by_its_tabs_name(kit: Kit) -> None:
    kit.saved(ArtifactChangeAsked(kind="copy_tab", part=kit.tab("Costs"), name="Next"))
    _, data = kit.file("excel")
    assert openpyxl.load_workbook(io.BytesIO(data)).sheetnames == ["Costs", "Next"]
    name, data = kit.file("csv")
    assert name == "Trip.zip"
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        assert packed.namelist() == ["Costs.csv", "Next.csv"]


def test_a_powerpoint_file_has_a_section_for_each_set_of_slides(kit: Kit) -> None:
    _, data = kit.file("powerpoint")
    deck: Any = Presentation(io.BytesIO(data))
    assert len(deck.slides) == 2
    assert deck.slides[0].notes_slide.notes_text_frame.text == "Wave."
    ids = [str(each.slide_id) for each in deck.slides]
    space = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
    sections = list(deck.part._element.iter(f"{space}section"))
    held: list[tuple[str, list[str]]] = [
        (each.get("name"), [slide.get("id") for slide in each.iter(f"{space}sldId")])
        for each in sections
    ]
    assert held == [("Talk", ids[:1]), ("Extra", ids[1:])]


def test_several_pages_are_a_web_page_each(kit: Kit) -> None:
    name, data = kit.file("web_page")
    assert name == "Trip.html"
    assert b"<title>Prices</title>" in data
    assert b"Train" in data
    kit.saved(ArtifactChangeAsked(kind="copy_tab", part=kit.tab("Prices"), name="Two"))
    name, data = kit.file("web_page")
    assert name == "Trip.zip"
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        assert packed.namelist() == ["Prices.html", "Two.html"]
