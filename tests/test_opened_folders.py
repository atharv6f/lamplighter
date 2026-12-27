"""The file tools and the undo in a folder of the Mac you opened, on real folders."""

import contextlib
import os
from collections.abc import Generator
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import BuiltinTools
from lamplighter.app.folder_handles import handle_on, undoer_on
from lamplighter.app.open_folder_tool import (
    NO_FOLDER,
    NOT_OPENED,
    OPEN_FOLDER,
    THROUGH_A_LINK,
    OpenFolderTool,
)
from lamplighter.app.opened_folders import (
    CLOSED_SINCE,
    NOT_OPEN,
    ONLY_TO_READ,
    SEARCHED_IN,
    FileToolsInFolders,
    OpenedFolders,
    UndoInFolders,
)
from lamplighter.core.disk_folders import NOT_A_PATH, TOO_WIDE, Places
from lamplighter.core.undo_offer import UNDONE, undo_offered, undone_at_yes
from lamplighter.core.undo_plan import UndoPlan
from lamplighter.ports import (
    Action,
    DiskFolder,
    EffectResult,
    Entry,
    Failure,
    FolderAccess,
    JsonObject,
    Plan,
    PutBack,
    ServerQuestion,
    ToolCallPart,
    ToolResult,
    Undoer,
    effect_key,
)
from tests.builtin_kit import tools_on
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC
from tests.test_asking import calls, one_run, payloads, says
from tests.undo_kit import RUN, Undoing, run, undoing

AT = "2026-12-27T09:00:00.000Z"
OLD, NEW = "old words\n", "new words\n"
STORE_FAILS = Failure("unavailable", "none", "made up", "DiskFolderStore/test")


class Opened:
    """The open folders as a test sets them. Satisfies DiskFolderStore."""

    def __init__(self) -> None:
        self.folders: tuple[DiskFolder, ...] | Failure = ()

    def now(self, path: Path, access: FolderAccess) -> None:
        self.folders = (DiskFolder(str(path), access, AT),)

    async def all(self) -> tuple[DiskFolder, ...] | Failure:
        return self.folders


class Rig:
    """A home folder with a work folder and a folder of yours in it, and the tools."""

    def __init__(self, tmp_path: Path) -> None:
        self.home = tmp_path.resolve() / "home"
        self.yours = self.home / "Documents" / "Taxes"
        self.yours.mkdir(parents=True)
        (self.yours / "a.txt").write_text(OLD)
        self.opened = Opened()

        def undo_too(undoer: Undoer) -> Undoer:
            return UndoInFolders(undoer, self.opened, lambda path: self.undoer(path))

        self.undo: Undoing = undoing(self.home, undoer=undo_too)
        blobs = self.undo.loop.blobs
        self.undoer = undoer_on(blobs)

        @contextlib.contextmanager
        def on(path: str) -> Generator[BuiltinTools]:
            with handle_on(path):
                yield tools_on(Path(path), blobs=blobs)

        self.tools = FileToolsInFolders(
            tools_on(self.undo.work, blobs=blobs),
            OpenedFolders(self.opened, str(self.home)),
            on,
        )

    @property
    def file(self) -> str:
        return str(self.yours / "a.txt")

    def call(self, name: str, **arguments: str) -> ToolResult:
        found = run(self.tools.call(name, dict(arguments)))
        assert isinstance(found, ToolResult), found
        return found

    def plan(self, name: str, **arguments: str) -> Plan | ToolResult | Failure:
        return run(self.tools.plan(name, dict(arguments)))

    def write(self, path: str, content: str = NEW) -> None:
        """Write a file as a run does, with its row in the ledger."""
        given: JsonObject = {"path": path, "content": content}
        plan = run(self.tools.plan("write_file", given))
        assert isinstance(plan, Plan), plan
        self.undo.commands += 1
        seq = 100 + self.undo.commands
        action = Action(
            session_id=SESSION,
            reply_seq=seq,
            call_index=0,
            attempt=0,
            tool="write_file",
            args=given,
            action_class="reversible_write",
            target=plan.target,
            effect_key=effect_key(SESSION, seq, 0, 0),
            action_hash="a" * 64,
            outward=False,
            seen_by_others=False,
        )
        ledger = self.undo.loop.ledger
        begun = run(ledger.begin(action, plan.probe, plan.undo))
        assert not isinstance(begun, Failure), begun
        done = run(self.tools.apply("write_file", given, plan))
        assert isinstance(done, ToolResult) and not done.is_error, done
        ended = EffectResult("done", {"text": done.text})
        assert run(ledger.finish(begun.effect.effect_id, ended)) is None

    def offered(self) -> UndoPlan:
        plan = run(undo_offered(SESSION, RUN, self.undo.undo_deps))
        assert isinstance(plan, UndoPlan), plan
        return plan


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_nothing_outside_the_work_folder_is_reached_until_you_open_it(rig: Rig) -> None:
    for name in ("read_file", "search_files"):
        found = rig.call(name, path=rig.file, pattern="words")
        assert (found.is_error, found.text) == (True, NOT_OPEN.format(path=rig.file))
    plan = rig.plan("write_file", path=rig.file, content=NEW)
    assert isinstance(plan, ToolResult) and plan.is_error
    assert Path(rig.file).read_text() == OLD


def test_a_folder_opened_to_read_is_read_and_never_changed(rig: Rig) -> None:
    rig.opened.now(rig.yours, "read")
    assert "old words" in rig.call("read_file", path=rig.file).text
    assert "old words" in rig.call("read_file", path="~/Documents/Taxes/a.txt").text
    for name, given in (
        ("write_file", {"content": NEW}),
        ("edit_file", {"old": "old", "new": "new"}),
    ):
        plan = rig.plan(name, path=rig.file, **given)
        assert isinstance(plan, ToolResult), plan
        assert plan.text == ONLY_TO_READ.format(folder=rig.yours)


def test_a_search_says_where_its_paths_start(rig: Rig) -> None:
    rig.opened.now(rig.yours, "read")
    found = rig.call("search_files", path=str(rig.yours), pattern="words")
    assert "a.txt" in found.text
    assert found.text.endswith(SEARCHED_IN.format(folder=rig.yours))
    # The work folder's own search says nothing of the kind.
    assert "below" not in rig.call("search_files", pattern="words").text


def test_the_work_folder_works_as_before(rig: Rig) -> None:
    rig.write("a.txt", OLD)
    assert (rig.undo.work / "a.txt").read_text() == OLD
    assert rig.tools.target("read_file", {"path": "a.txt"}) == "a.txt"
    whole = str(rig.undo.work / "a.txt")
    assert "old words" in rig.call("read_file", path=whole).text


def test_the_policy_and_the_card_see_the_whole_path(rig: Rig) -> None:
    rig.opened.now(rig.yours, "change")
    given: JsonObject = {"path": "~/Documents/Taxes/a.txt", "content": NEW}
    plan = run(rig.tools.plan("write_file", given))
    assert isinstance(plan, Plan)
    assert plan.target == rig.tools.target("write_file", given) == rig.file


def test_a_folder_you_closed_since_the_plan_takes_no_change(rig: Rig) -> None:
    rig.opened.now(rig.yours, "change")
    given: JsonObject = {"path": rig.file, "content": NEW}
    plan = run(rig.tools.plan("write_file", given))
    assert isinstance(plan, Plan)
    rig.opened.now(rig.yours, "read")
    done = run(rig.tools.apply("write_file", given, plan))
    assert isinstance(done, ToolResult) and done.is_error
    assert Path(rig.file).read_text() == OLD


def test_a_link_in_the_folders_place_leads_nowhere(rig: Rig) -> None:
    rig.opened.now(rig.yours, "read")
    elsewhere = rig.home / "Private"
    rig.yours.rename(elsewhere)
    rig.yours.symlink_to(elsewhere)
    found = rig.call("read_file", path=rig.file)
    assert found.is_error and "a link stands in its place" in found.text
    # And one inside the folder is not followed, as in the work folder.
    rig.opened.now(elsewhere, "read")
    (elsewhere / "out").symlink_to(rig.undo.work)
    assert rig.call("read_file", path=str(elsewhere / "out" / "b.txt")).is_error


def test_a_change_is_told_from_no_change_after_a_kill(rig: Rig) -> None:
    rig.opened.now(rig.yours, "change")
    given: JsonObject = {"path": rig.file, "content": NEW}
    plan = run(rig.tools.plan("write_file", given))
    assert isinstance(plan, Plan) and plan.probe is not None
    assert run(rig.tools.check(plan.probe)) is False
    assert not isinstance(run(rig.tools.apply("write_file", given, plan)), Failure)
    assert run(rig.tools.check(plan.probe)) is True
    rig.opened.folders = ()
    assert run(rig.tools.check(plan.probe)) is None


def test_a_store_that_fails_is_given_as_the_failure(rig: Rig) -> None:
    rig.opened.folders = STORE_FAILS
    given: JsonObject = {"path": rig.file, "content": NEW}
    assert run(rig.tools.call("read_file", given)) == STORE_FAILS
    assert run(rig.tools.plan("write_file", given)) == STORE_FAILS


def test_undo_puts_back_a_change_and_takes_away_a_new_file(rig: Rig) -> None:
    rig.opened.now(rig.yours, "change")
    rig.write(rig.file)
    rig.write(str(rig.yours / "new" / "b.txt"))
    rig.write("c.txt")
    plan = rig.offered()
    assert [item.heading for item in plan.items] == ["will_undo"] * 3
    said = run(undone_at_yes(SESSION, plan, rig.undo.undo_deps))
    assert said == UNDONE.format(undone=3, left=0)
    assert Path(rig.file).read_text() == OLD
    assert not (rig.yours / "new" / "b.txt").exists()
    assert not (rig.undo.work / "c.txt").exists()


def test_undo_leaves_what_you_changed_since(rig: Rig) -> None:
    rig.opened.now(rig.yours, "change")
    rig.write(rig.file)
    Path(rig.file).write_text("your own words\n")
    [item] = rig.offered().items
    assert (item.heading, item.reason) == (
        "changed_since",
        f"{rig.file} changed after the run",
    )


@pytest.mark.parametrize("access", [None, "read"])
def test_undo_changes_nothing_in_a_folder_not_open_to_change(
    rig: Rig, access: FolderAccess | None
) -> None:
    rig.opened.now(rig.yours, "change")
    rig.write(rig.file)
    plan = rig.offered()
    if access is None:
        rig.opened.folders = ()
    else:
        rig.opened.now(rig.yours, access)
    [item] = rig.offered().items
    assert (item.heading, item.reason) == ("cannot_undo", CLOSED_SINCE)
    # Nor when it was closed after the plan was shown.
    undoer = rig.undo.undoer
    [change] = plan.items[0].paths
    put = run(undoer.put_back(change.path, change.after, change.before))
    assert put == PutBack("failed", CLOSED_SINCE)
    assert run(undoer.entry_of(change.path)) == Entry("other")
    assert Path(rig.file).read_text() == NEW


# The tool that asks.


def asking(rig: Rig) -> OpenFolderTool:
    places = Places(str(rig.home), str(rig.undo.work), (str(rig.home / "Lamp"),))
    return OpenFolderTool(rig.opened, places)


def asked(rig: Rig, path: str, access: str = "read") -> Plan | ToolResult | Failure:
    return run(asking(rig).plan(OPEN_FOLDER, {"path": path, "access": access}))


def test_it_asks_for_the_folder_as_it_is_on_the_disk(rig: Rig) -> None:
    plan = asked(rig, "~/Documents/Taxes/", "change")
    assert isinstance(plan, Plan)
    assert plan.target == str(rig.yours)
    assert plan.whole == {"folder": str(rig.yours), "access": "change"}
    [entry] = asking(rig).list_tools()
    # It gives more power, so its yes takes a touch, and only on the Mac.
    assert entry.standing and entry.action_class == "irreversible"
    assert not plan.press_is_enough


def test_what_can_never_be_opened_is_not_asked_about(rig: Rig) -> None:
    link = rig.home / "Documents" / "short"
    link.symlink_to(rig.yours)
    for path, text in (
        ("Documents", NOT_A_PATH),
        ("~", TOO_WIDE),
        ("~/Nowhere", NO_FOLDER),
        (rig.file, NO_FOLDER),
        (str(link), THROUGH_A_LINK.format(real=rig.yours)),
    ):
        found = asked(rig, path)
        assert isinstance(found, ToolResult), path
        assert (found.is_error, found.text) == (True, text)


def test_a_folder_open_already_needs_no_question(rig: Rig) -> None:
    rig.opened.now(rig.yours, "read")
    found = asked(rig, str(rig.yours))
    assert isinstance(found, ToolResult) and not found.is_error
    # More than you gave is asked for again.
    assert isinstance(asked(rig, str(rig.yours), "change"), Plan)
    rig.opened.now(rig.yours, "change")
    assert isinstance(asked(rig, str(rig.yours)), ToolResult)


def test_its_question_takes_a_touch_on_the_mac_and_shows_the_folder(rig: Rig) -> None:
    given: JsonObject = {"path": "~/Documents/Taxes", "access": "change"}
    turns = [calls(ToolCallPart("c1", OPEN_FOLDER, given)), says("No answer came.")]
    loop = in_memory(ModelByRequest(in_order(*turns)), tools=asking(rig))
    events = run(one_run(loop, SPEC, "Look at my taxes."))
    [asked_for] = payloads(events, "approval_asked")
    assert asked_for["whole"] == {"folder": str(rig.yours), "access": "change"}
    assert asked_for["code_reason"] == "standing_change"
    assert asked_for["only_on_mac"] is True


def test_after_your_yes_it_says_what_you_opened_and_opens_nothing(rig: Rig) -> None:
    tool, given = asking(rig), {"path": str(rig.yours), "access": "change"}
    plan = run(tool.plan(OPEN_FOLDER, given))
    assert isinstance(plan, Plan) and plan.probe is not None

    def said() -> ToolResult | ServerQuestion | Failure:
        return run(tool.apply(OPEN_FOLDER, given, plan))

    assert said() == ToolResult(NOT_OPENED, True, "none")
    assert run(tool.check(plan.probe)) is False
    rig.opened.now(rig.yours, "read")
    found = said()
    assert isinstance(found, ToolResult) and not found.is_error
    assert "change nothing" in found.text
    assert run(tool.check(plan.probe)) is True
    assert run(tool.check({"kind": "another"})) is None
    rig.opened.folders = STORE_FAILS
    assert said() == STORE_FAILS
    assert run(tool.check(plan.probe)) is None


def test_a_read_only_folder_of_the_disk_is_a_refusal_and_no_crash(rig: Rig) -> None:
    rig.opened.now(rig.yours, "read")
    for each in os.listdir(rig.yours):
        os.unlink(rig.yours / each)
    rig.yours.rmdir()
    found = rig.call("read_file", path=rig.file)
    assert found.is_error and "could not be opened" in found.text
