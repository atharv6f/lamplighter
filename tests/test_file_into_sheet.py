"""A sheet made from a file you added to a chat."""

import asyncio
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from lamplighter.adapters import fake_workbook
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.core.artifact_replies import NO_FILE, TEXT_OR_FILE
from lamplighter.core.artifact_tabs import tab_view, tabs_of
from lamplighter.core.file_into_document import NOT_WORD
from lamplighter.core.kept_file import keep_file
from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.sheet_from_file import NO_TABLE
from lamplighter.core.sheet_values import TableValues, work_out
from lamplighter.ports import ArtifactAt, AttachedFile, JsonValue, ToolCallPart
from tests.artifact_chat import FORMS, ArtifactChat, call, open_chat, plain_text
from tests.file_readers import FAKE_READERS
from tests.made_pdf import made_pdf

COSTS = fake_workbook(
    (
        "Costs",
        [
            ["Cost", "Each time", "Times", "First year"],
            ["Rent", 2440, 12, "=B2*C2"],
            ["Movers", 780, 1, "=B3*C3"],
            ["Total", None, None, "=SUM(D2:D3)"],
        ],
    )
)


@pytest.fixture
def chat(tmp_path: Path) -> Iterator[ArtifactChat]:
    opened = open_chat(tmp_path)
    yield opened
    opened.world.connection.close()


def added(chat: ArtifactChat, data: bytes, name: str) -> AttachedFile:
    file = asyncio.run(keep_file(FAKE_READERS, chat.loop.blobs, name, data))
    assert isinstance(file, AttachedFile), file
    return file


def from_file(number: int = 1, **more: JsonValue) -> ToolCallPart:
    return call("make_artifact", **{"type": "sheet", "file": number, **more})


def sheets(chat: ArtifactChat) -> list[ArtifactAt]:
    heads = asyncio.run(chat.world.library.all(True))
    assert isinstance(heads, tuple), heads
    found = [
        asyncio.run(chat.world.library.get(each.artifact_id))
        for each in reversed(heads)
    ]
    return [each for each in found if isinstance(each, ArtifactAt)]


def table(at: ArtifactAt) -> SheetTable:
    (only,) = read_sheet(at.parts)
    return only


def test_an_excel_file_becomes_a_sheet_with_its_formulas(chat: ArtifactChat) -> None:
    file = added(chat, COSTS, "Flat costs.xlsx")
    (result,) = chat.run(from_file(), files=[file])
    (sheet,) = sheets(chat)
    costs = table(sheet)
    assert (sheet.head.title, costs.name, len(costs.rows)) == ("Flat costs", "Costs", 2)
    assert costs.columns[3].formula is not None and costs.columns[3].total is not None
    said = plain_text(result)
    assert "Every row of Flat costs.xlsx is in it." in said
    # The total is told, so the model never works it out itself.
    assert "30060" in said.replace(",", "")
    assert "Tell the user" not in said
    # The file is still what it was.
    assert asyncio.run(chat.loop.blobs.get(file.original)) == COSTS


def test_the_rules_come_once_with_a_sheet_from_a_file_and_when_one_is_read(
    chat: ArtifactChat,
) -> None:
    def read(saved: str) -> ToolCallPart:
        named = re.search(r"a-[0-9a-f]{12}", saved)
        assert named is not None
        return call("read_artifact", id=named[0])

    file = added(chat, COSTS, "Costs.xlsx")
    made, again = chat.run(from_file(), read, files=[file])
    rules = FORMS["sheet"].how_to
    assert rules in plain_text(made) and rules not in plain_text(again)
    # Another run doesn't see that result, so it is told again.
    (later,) = chat.run(read(plain_text(made)))
    assert rules in plain_text(later)


def test_what_a_file_says_is_text_from_outside(chat: ArtifactChat) -> None:
    (result,) = chat.run(from_file(), files=[added(chat, COSTS, "Costs.xlsx")])
    (sheet,) = sheets(chat)
    assert sheet.head.outside and result["outside"] is True


def test_a_csv_file_becomes_a_sheet_and_may_get_another_title(
    chat: ArtifactChat,
) -> None:
    teas = added(chat, b"Tea,Cups\nOolong,3\n", "teas.csv")
    chat.run(from_file(2, title="My teas"), files=[added(chat, b"Hi", "a.txt"), teas])
    (sheet,) = sheets(chat)
    assert (sheet.head.title, table(sheet).name) == ("My teas", "teas")


def test_the_file_of_an_earlier_message_is_found_by_its_number(
    chat: ArtifactChat,
) -> None:
    chat.run(files=[added(chat, COSTS, "Costs.xlsx")])
    chat.run(from_file())
    assert len(sheets(chat)) == 1


def test_what_did_not_come_along_is_told(chat: ArtifactChat) -> None:
    rows: list[list[object]] = [["Tea", "Cups"], ["Oolong", 3], ["Black", "=B2+1"]]
    file = added(chat, fake_workbook(("Teas", rows)), "Teas.xlsx")
    (result,) = chat.run(from_file(), files=[file])
    said = plain_text(result)
    assert "Tell the user what is not as in the file:\n- B3: " in said


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        (from_file(4), NO_FILE.format(number=4)),
        (from_file(text="{}"), TEXT_OR_FILE),
        (from_file(type="document"), NOT_WORD),
        (from_file(2), NO_TABLE),
        (from_file(3), NO_TABLE),
    ],
)
def test_a_file_that_makes_no_sheet_makes_nothing_and_says_why(
    chat: ArtifactChat, asked: ToolCallPart, why: str
) -> None:
    files = [
        added(chat, COSTS, "Costs.xlsx"),
        added(chat, b"Dear Sam", "letter.txt"),
        added(chat, made_pdf("Green tea"), "tea.pdf"),
    ]
    (result,) = chat.run(asked, files=files)
    assert plain_text(result) == f"Nothing was made. {why}"
    assert sheets(chat) == []


def test_a_file_that_is_gone_makes_nothing(chat: ArtifactChat) -> None:
    file = added(chat, COSTS, "Costs.xlsx")
    del chat.loop.blobs.by_hash[file.original.sha256]
    (result,) = chat.run(from_file(), files=[file])
    assert result["is_error"] is True and sheets(chat) == []


def test_an_excel_file_with_tabs_has_them_here_too(chat: ArtifactChat) -> None:
    paid: list[list[object]] = [
        ["Kind", "Price"],
        ["Meals", 40],
        ["Travel", 22],
        ["Meals", 20],
    ]
    spent = "=SUMIFS(Paid!$B$2:$B$4,Paid!$A$2:$A$4,A{row})"
    plan: list[list[object]] = [
        ["Kind", "Planned", "Spent"],
        *(
            [kind, 100, spent.format(row=at)]
            for at, kind in ((2, "Meals"), (3, "Travel"))
        ),
    ]
    data = fake_workbook(("Plan", plan), ("Paid", paid))
    (result,) = chat.run(from_file(), files=[added(chat, data, "January.xlsx")])
    (sheet,) = sheets(chat)
    assert [(tab.name, tab.type) for tab in tabs_of(sheet)] == [
        ("Plan", "sheet"),
        ("Paid", "sheet"),
    ]
    said = plain_text(result)
    assert "Every row of January.xlsx is in it." in said

    first, _ = tabs_of(sheet)
    (table_there,) = tables_of(tab_view(sheet, first))
    values = asyncio.run(
        work_out(IronCalcCalculator(()), table_there, date(2026, 1, 5))
    )
    assert isinstance(values, TableValues)
    assert [row[2] for row in values.rows] == [60, 22]
