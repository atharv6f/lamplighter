"""A chat saves a draft with a sheet attached, and code makes the file."""

import asyncio
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import openpyxl
import pytest

from lamplighter.adapters import (
    FakeWordReader,
    FakeWorkbookReader,
    XlsxWorkbooks,
)
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.core import ArtifactParts, artifact_run_spec, run_turn
from lamplighter.core.artifact_tabs import Tab, tab_part
from lamplighter.core.attached_sheet import asks_for_a_sheet, takes_the_file
from lamplighter.core.changed_call import read_may_change
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.event_types import APPROVAL_ASKED, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.link import Outside, new_fold, timeline_of
from lamplighter.core.policy import CARRIED_OVER, Rule
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sheet_excel import EXCEL_MEDIA_TYPE, ExcelMaker
from lamplighter.ports import (
    HANDED_FILE_SCHEMA,
    LAST,
    ArtifactChange,
    BlobHandle,
    ByRun,
    ChangedBy,
    ChangedCall,
    Failure,
    JsonObject,
    JsonValue,
    NewEvent,
    SetTitle,
    SheetCalculator,
    ToldLine,
    ToolCallPart,
    ToolEntry,
    ToolSpec,
    Unreadable,
    event_id_for,
    handed_file,
    output_id,
    to_plain,
    utc_text,
)
from lamplighter.ports import owner_records as records
from tests.artifact_kit import ARTIFACT, YOU, World, new, open_world, part_id, text
from tests.job_life_kit import VENUE, JobLife, ends, says
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.question_kit import asks as calls
from tests.run_history import AT, SESSION
from tests.run_history import SPEC as PLAIN_CHAT
from tests.sheet_kit import TODAY, FailingCalculator
from tests.sqlite.helpers import run
from tests.test_account_step import HOME, LEE, OPEN, WORK, Chat, asks
from tests.test_changed_call import pressed
from tests.test_what_a_change_carries import MailInBoth

OFFICE = replace(WORK, company=True)
PHONE = "+1 415 555 0132"
TOOL = "draft_with_sheet"
FORM = SheetForm(IronCalcCalculator(()), lambda: TODAY)
SHEET: JsonObject = {
    "name": "Receipts",
    "columns": [
        {"name": "Where", "key": True},
        {"name": "Amount", "type": "money", "currency": "$", "total": "=SUM([Amount])"},
    ],
    "rows": [{"Where": "Alma", "Amount": 46.5}, {"Where": "Taxi", "Amount": 22}],
}
_ADDRESSED: JsonObject = {
    "type": "object",
    "properties": {
        "file": HANDED_FILE_SCHEMA,
        "to": {"type": "array", "items": {"type": "string"}},
        "subject": {"type": "string"},
    },
    "required": ["file", "subject"],
    "additionalProperties": False,
}


@dataclass
class DraftsWithSheets(MailInBoth):
    """Two mailboxes, each with a tool that drafts with a sheet. A ToolProvider."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the mailboxes' own tools, and the one with a sheet in each."""
        entries = super().list_tools()
        drafts = [each for each in entries if each.spec.name.endswith("__draft")]
        schema = asks_for_a_sheet(_ADDRESSED, "file")
        return (
            *entries,
            *(
                replace(
                    each,
                    spec=ToolSpec(each.spec.name + "_with_sheet", "Draft.", schema),
                    sheet_into="file",
                )
                for each in drafts
            ),
        )


def spec_with(*rules: Rule) -> RunSpec:
    """Give a chat with both mailboxes and artifacts, and these rules first."""
    sets = tuple(
        GrantedSet(
            f"{each.id}.all",
            "Mail.",
            tuple(f"{each.id}__{name}" for name in ("draft", TOOL, "find")),
            each,
        )
        for each in (HOME, OFFICE)
    )
    made = replace(PLAIN_CHAT, connector_sets=sets, rules=(*rules, *PLAIN_CHAT.rules))
    return artifact_run_spec(made, {"sheet": FORM, "document": MarkdownDocuments()})


def artifacts_of(world: World, calculator: SheetCalculator) -> ArtifactParts:
    """Give what a run works with artifacts by, on these stores."""
    return ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {"sheet": FORM, "document": MarkdownDocuments()},
        FakeWorkbookReader(),
        FakeWordReader(),
        ExcelMaker(calculator, XlsxWorkbooks()),
    )


@dataclass
class Desk:
    """A chat on two mailboxes and the artifacts of this Mac."""

    world: World
    calculator: SheetCalculator = field(default_factory=lambda: IronCalcCalculator(()))
    tools: DraftsWithSheets = field(
        default_factory=lambda: DraftsWithSheets(accounts=(HOME, OFFICE))
    )
    chat: Chat = field(init=False)

    def __post_init__(self) -> None:
        """Open the chat's own parts, with the artifacts among them."""
        loop = in_memory(ModelByRequest(in_order(DONE)), tools=self.tools)
        loop.artifacts = artifacts_of(self.world, self.calculator)
        self.chat = Chat(self.tools, loop)

    def has_sheet(
        self,
        sheet: JsonObject = SHEET,
        by: ChangedBy = YOU,
        kept_here: bool = False,
    ) -> None:
        """Save a sheet that you or a session made."""
        numbers = iter(range(1, 1_000))
        parts = FORM.read(json.dumps(sheet), lambda: part_id(next(numbers)))
        assert not isinstance(parts, Unreadable), parts
        made = replace(new(*parts), type="sheet", title="January: receipts", by=by)
        if kept_here:
            made = replace(made, asker="kept_run")
        saved = run(self.world.store.make(made))
        assert not isinstance(saved, Failure), saved

    def renames_it(self, title: str) -> None:
        edit = SetTitle("January: receipts", title)
        change = ArtifactChange(ARTIFACT, "c-1", (edit,), YOU, "you", False)
        saved = run(self.world.store.save(change))
        assert not isinstance(saved, Failure), saved

    def said(self, text: str, *calls: ToolCallPart, spec: RunSpec) -> "Desk":
        self.chat.said(text, *calls, spec=spec)
        return self

    def yes(self, *changes: ChangedCall, spec: RunSpec) -> None:
        """Press yes on the open question, with what you changed first."""
        loop = self.chat.loop
        assert loop is not None
        (asked,) = self.questions()
        press = pressed(asked, utc_text(loop.clock.now()), *changes)

        async def answered() -> None:
            accepted = await loop.inbox.accept(press)
            assert not isinstance(accepted, Failure), accepted
            await run_turn(SESSION, spec, loop.deps)

        asyncio.run(answered())

    def questions(self) -> list[JsonObject]:
        return [e.payload for e in self.chat.events() if e.type == APPROVAL_ASKED]

    def last(self) -> JsonObject:
        return [e.payload for e in self.chat.events() if e.type == TOOL_RESULT][-1]

    def book(self) -> openpyxl.Workbook:
        """Open the file that the one draft had attached."""
        ((_, arguments),) = self.tools.done
        argument = arguments["file"]
        assert isinstance(argument, dict)
        file = handed_file(argument)
        assert file is not None and self.chat.loop is not None
        data = asyncio.run(self.chat.loop.deps.blobs.get(file.file))
        assert isinstance(data, bytes)
        return openpyxl.load_workbook(io.BytesIO(data))


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(open_world(tmp_path))


def with_sheet(
    sheet: str = ARTIFACT, account: str | None = None, call_id: str = "d1"
) -> ToolCallPart:
    given: JsonObject = {"sheet": sheet, "to": [LEE], "subject": "Receipts"}
    return asks(TOOL, given, account=account, call_id=call_id)


ASK = f"Draft an email to {LEE} with my receipts."
SPEC = spec_with()


def test_the_draft_holds_the_excel_file_and_nobody_is_asked(desk: Desk) -> None:
    desk.has_sheet()
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    ((name, arguments),) = desk.tools.done
    assert name == "gmail__draft_with_sheet"
    assert list(arguments) == ["file", "to", "subject"]
    file = arguments["file"]
    assert isinstance(file, dict)
    assert (file["name"], file["media_type"]) == (
        "January receipts.xlsx",
        EXCEL_MEDIA_TYPE,
    )
    cells = [cell.value for row in desk.book()["Receipts"].iter_rows() for cell in row]
    assert {"Alma", 46.5, "Taxi", 22} <= set(cells)
    assert desk.questions() == []


def test_the_model_s_call_is_kept_as_it_was_made(desk: Desk) -> None:
    desk.has_sheet()
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    replies = [e.payload for e in desk.chat.events() if e.type == "model_response"]
    assert ARTIFACT in json.dumps(replies)
    assert "sha256" not in json.dumps(replies)


def test_a_sheet_that_is_not_there_is_refused_and_nothing_is_saved(desk: Desk) -> None:
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    assert "No artifact has the id" in str(desk.last()["text"])
    assert desk.last()["refused"] is True
    assert desk.tools.done == []


def test_only_a_sheet_can_be_attached(desk: Desk) -> None:
    desk.world.make(text(1, "Bring bread."))
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    assert "Only a sheet can be attached" in str(desk.last()["text"])
    assert desk.tools.done == []


def test_the_file_has_the_sheets_of_every_tab(desk: Desk) -> None:
    numbers = iter(range(1, 1_000))
    sheet = Tab(part_id(900), "Costs", "sheet")
    table = FORM.read(json.dumps(SHEET), lambda: part_id(next(numbers)))
    assert not isinstance(table, Unreadable), table
    held = (
        tab_part(Tab(part_id(901), "Plan", "document"), LAST),
        replace(text(902, "Bring bread."), parent=part_id(901)),
        tab_part(sheet, LAST),
        *(
            each if each.parent else replace(each, parent=part_id(900))
            for each in table
        ),
    )
    saved = run(desk.world.store.make(replace(new(*held), type="document")))
    assert not isinstance(saved, Failure), saved
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    # The table is alone in its tab, so it goes by what stands on the tab.
    assert desk.book().sheetnames == ["Costs"]


def test_a_sheet_kept_on_this_mac_is_named_to_you_and_not_to_the_model(
    desk: Desk,
) -> None:
    desk.has_sheet(by=ByRun("s-kept", "r-1"), kept_here=True)
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    result = desk.last()
    assert "No artifact has the id" in str(result["text"])
    assert "January" not in str(result["text"])
    assert "January: receipts" in str(result["left_out"])
    assert desk.tools.done == []


def test_a_run_with_no_artifacts_can_attach_none(desk: Desk) -> None:
    desk.has_sheet()
    desk.said(ASK, OPEN, with_sheet(), spec=replace(SPEC, artifact_types=()))
    assert "This session has no sheets" in str(desk.last()["text"])
    assert desk.tools.done == []


def test_a_sheet_that_can_t_be_worked_out_is_said_and_the_run_goes_on(
    tmp_path: Path,
) -> None:
    desk = Desk(open_world(tmp_path), FailingCalculator())
    desk.has_sheet()
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    assert "This sheet takes too long. Nothing was saved." in str(desk.last()["text"])
    assert desk.tools.done == []


ASKS_FIRST = spec_with(Rule("mine", "ask", tool=f"gmail__{TOOL}"))


def test_your_yes_is_to_the_file_you_were_shown(desk: Desk) -> None:
    desk.has_sheet()
    desk.said(ASK, OPEN, with_sheet(), spec=ASKS_FIRST)
    assert desk.tools.done == []
    (asked,) = desk.questions()
    assert "January receipts.xlsx" in str(asked["summary"])
    desk.renames_it("February")
    desk.yes(spec=ASKS_FIRST)
    ((_, arguments),) = desk.tools.done
    assert "January receipts.xlsx" in str(arguments["file"])


def test_you_can_change_the_words_on_the_card_and_not_the_file(desk: Desk) -> None:
    desk.has_sheet()
    desk.said(ASK, OPEN, with_sheet(), spec=ASKS_FIRST)
    question = question_of(desk)
    assert [each.name for each in question.arguments] == ["file", "to", "subject"]
    assert question.may_change is not None
    (changeable,) = question.may_change
    assert [each.name for each in changeable.arguments] == ["to", "subject"]
    desk.yes(ChangedCall(0, {"subject": "For January"}), spec=ASKS_FIRST)
    ((_, arguments),) = desk.tools.done
    assert arguments["subject"] == "For January"
    assert "January receipts.xlsx" in str(arguments["file"])


def question_of(desk: Desk) -> records.Question:
    told = timeline_of(new_fold(SESSION, Outside()), desk.chat.events())
    (found,) = [each for each in told.items if isinstance(each, records.Question)]
    return found


COMPANY = Rule("company_account", "ask", tool=f"gmail2__{TOOL}")
AT_WORK = spec_with(COMPANY)
MAIL: JsonObject = {"from": "mira@fenwick.example", "text": f"Call me on {PHONE}."}
WITH_A_NUMBER: JsonObject = {
    "name": "People",
    "columns": [{"name": "Who", "key": True}, {"name": "Phone"}],
    "rows": [{"Who": "Mira", "Phone": "(415) 555-0132"}],
}
FOR_WORK = f"Draft an email to {LEE} with my people, in my Work account."


def test_a_detail_in_the_sheet_is_named_before_work_gets_it(desk: Desk) -> None:
    desk.has_sheet(WITH_A_NUMBER)
    desk.tools.mail = {"gmail": MAIL}
    desk.said("Any news?", OPEN, asks("find", {}), spec=AT_WORK)
    desk.said(FOR_WORK, with_sheet(account="Work"), spec=AT_WORK)
    (asked,) = desk.questions()
    assert asked["rule_id"] == CARRIED_OVER
    assert "the phone number (415) 555-0132 from Gmail: Personal" in str(asked)


MAIL_READ = ({"name": "gmail__find"}, {"text": json.dumps(MAIL)})


async def _read_in(
    desk: Desk, session: str, *looks: tuple[JsonObject, JsonObject]
) -> None:
    # Another session called these tools, each with what it gave.
    assert desk.chat.loop is not None
    events: list[NewEvent] = []
    for intent, given in looks:
        events.append(NewEvent(TOOL_INTENT, 1, intent, AT))
        cause = event_id_for(session, len(events))
        result = {**given, "is_error": False}
        events.append(NewEvent(TOOL_RESULT, 1, result, AT, cause=cause))
    saved = await desk.chat.loop.deps.log.append(session, events, 0)
    assert not isinstance(saved, Failure), saved


def test_a_detail_that_another_session_put_in_the_sheet_is_named_too(
    desk: Desk,
) -> None:
    # The job that filled the sheet read your own mail. This chat never did.
    desk.has_sheet(WITH_A_NUMBER, by=ByRun("s-job", "r-1"))
    asyncio.run(_read_in(desk, "s-job", MAIL_READ))
    desk.said(FOR_WORK, OPEN, with_sheet(account="Work"), spec=AT_WORK)
    (asked,) = desk.questions()
    assert asked["rule_id"] == CARRIED_OVER


def test_the_rest_of_a_long_mail_is_the_account_s_too(desk: Desk) -> None:
    # A long answer is cut, and a tool of the app's own gives the rest of it.
    whole = BlobHandle("ab" * 32, 50_000, "text/plain")
    cut: JsonObject = {"text": "Dear Jo,", "full_output": to_plain(whole)}
    rest: JsonObject = {"name": "read_output", "target": output_id(whole)}
    desk.has_sheet(WITH_A_NUMBER, by=ByRun("s-job", "r-1"))
    looks = (({"name": "gmail__find"}, cut), (rest, {"text": f"I am on {PHONE}."}))
    asyncio.run(_read_in(desk, "s-job", *looks))
    desk.said(FOR_WORK, OPEN, with_sheet(account="Work"), spec=AT_WORK)
    (asked,) = desk.questions()
    assert "(415) 555-0132 from Gmail: Personal" in str(asked)


def test_a_detail_is_named_when_what_its_writer_read_is_gone(desk: Desk) -> None:
    # A deleted chat leaves its sheets and takes with it what it had read.
    desk.has_sheet(WITH_A_NUMBER, by=ByRun("s-deleted", "r-1"))
    desk.said(FOR_WORK, OPEN, with_sheet(account="Work"), spec=AT_WORK)
    (asked,) = desk.questions()
    assert asked["rule_id"] == CARRIED_OVER
    assert "(415) 555-0132 from a chat or job you deleted" in str(asked)


def test_a_long_list_of_details_still_fits_the_question(desk: Desk) -> None:
    people = [f"guest{number}@fenwick.example" for number in range(300)]
    rows: list[JsonValue] = [{"Who": each, "Phone": ""} for each in people]
    desk.has_sheet({**WITH_A_NUMBER, "rows": rows})
    desk.tools.mail = {"gmail": {"from": people[0], "text": " ".join(people)}}
    desk.said("Any news?", OPEN, asks("find", {}), spec=AT_WORK)
    desk.said(FOR_WORK, with_sheet(account="Work"), spec=AT_WORK)
    (asked,) = desk.questions()
    assert str(asked["summary"]).count("from Gmail: Personal") == 5
    assert "and more like these" in str(asked["summary"])


@pytest.mark.parametrize(("tool", "offered"), [("draft", ["gmail2"]), (TOOL, [])])
def test_the_card_offers_no_organization_s_account_for_a_sheet(
    desk: Desk, tool: str, offered: list[str]
) -> None:
    # Its words are not on the card, and were never held against that account.
    desk.has_sheet()
    ask_first = spec_with(Rule("mine", "ask", tool=f"gmail__{tool}"))
    call = with_sheet() if tool == TOOL else asks("draft", {"to": LEE})
    desk.said(ASK, OPEN, call, spec=ask_first)
    (asked,) = desk.questions()
    may = read_may_change(asked["may_change"])
    assert may is not None
    assert [each.id for each in may.accounts] == offered


def test_a_kill_before_the_call_is_in_the_log_keeps_the_file_it_had(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.has_sheet()
    loop = desk.chat.loop
    assert loop is not None
    append = loop.log.append

    async def killed(session_id: str, events: Sequence[NewEvent], after: int) -> object:
        if any(each.payload.get("name") == f"gmail__{TOOL}" for each in events):
            return Failure("unavailable", "none", "Killed here.", "test")
        return await append(session_id, events, after)

    monkeypatch.setattr(loop.log, "append", killed)
    desk.said(ASK, OPEN, with_sheet(), spec=SPEC)
    assert desk.tools.done == []
    monkeypatch.undo()
    desk.renames_it("February")
    assert asyncio.run(run_turn(SESSION, SPEC, loop.deps)) is not None
    ((_, arguments),) = desk.tools.done
    assert "January receipts.xlsx" in str(arguments["file"])


def test_a_sheet_with_no_such_detail_is_asked_about_as_ever(desk: Desk) -> None:
    desk.has_sheet()
    desk.tools.mail = {"gmail": MAIL}
    desk.said("Any news?", OPEN, asks("find", {}), spec=AT_WORK)
    desk.said(FOR_WORK, with_sheet(account="Work"), spec=AT_WORK)
    (asked,) = desk.questions()
    assert asked["rule_id"] == COMPANY.id


def test_a_job_s_draft_that_needs_your_yes_is_asked_about_after_its_reply(
    desk: Desk,
) -> None:
    desk.has_sheet()
    free = tuple(
        Rule(f"free-{tool}", "allow", tool=tool) for tool in ("open_gmail", "end_job")
    )
    spec = replace(
        spec_with(*free, Rule("mine", "ask", tool=f"gmail__{TOOL}")),
        approval_ms=86_400_000,
    )
    job = JobLife(
        replace(VENUE, told=(ToldLine(f"Draft an email to {LEE}."),)),
        tools=lambda _clock: desk.tools,
        spec=spec,
    )
    job.loop.artifacts = artifacts_of(desk.world, desk.calculator)
    row = job.run(calls(OPEN), calls(with_sheet()), ends(), says("A draft waits."))
    assert desk.tools.done == []
    follow_up = follow_up_spec(job_run_spec(spec))
    job.turn(row, follow_up)
    job.answer(row, "yes", follow_up, says("Drafted."))
    ((_, arguments),) = desk.tools.done
    assert "January receipts.xlsx" in str(arguments["file"])


def test_a_model_is_asked_for_the_sheet_where_the_tool_takes_the_file() -> None:
    entry = next(
        each for each in DraftsWithSheets().list_tools() if each.sheet_into == "file"
    )
    asked: Any = entry.spec.arguments_schema
    # The order counts: a model writes the arguments as it reads them.
    assert list(asked["properties"]) == ["sheet", "to", "subject"]
    assert asked["required"] == ["sheet", "subject"]
    assert takes_the_file(entry) == _ADDRESSED
