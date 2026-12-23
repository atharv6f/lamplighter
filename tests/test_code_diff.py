"""`lamplighter code diff`: a copy's newest change, with hidden characters shown."""

import asyncio
import dataclasses
import io
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.app import main as main_module
from lamplighter.app.code_commands import DIFF_CUT, CodeParts, show_diff
from lamplighter.app.config import Config
from lamplighter.app.main import main
from lamplighter.core import NO_CODE_SETTINGS
from lamplighter.ports import ChangedFile, Failure, Snapshot, WorkspaceHandle
from scripts.measure.own_settings import without_coding
from tests.config_kit import put_in_use
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import parts_on
from tests.test_coding_build import coded
from tests.test_store_commands import settings_for
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
AT = "2026-11-26T07:30:00.000Z"


class SavedWorkspace(InMemoryWorkspace):
    """A workspace whose newest save is the snapshot a test gives."""

    def __init__(self, root: Path, newest: Snapshot) -> None:
        super().__init__(root, REPOS, {"shop": CODE_RULES})
        self._newest = newest

    async def newest(self, workspace_id: str) -> Snapshot | None | Failure:
        return self._newest


def shown(workspace: InMemoryWorkspace, workspace_id: str) -> tuple[int, str, str]:
    """Run `code diff` on the workspace, and give its exit code and what it said."""
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts: CodeParts = parts_on(Path("unused.sock"), keyboard, screen, errs)
    try:
        code = asyncio.run(show_diff(workspace, workspace_id, parts))
    finally:
        keyboard.done()
    return code, screen.getvalue(), errs.getvalue()


def made(folder: Path) -> tuple[InMemoryWorkspace, WorkspaceHandle]:
    """A workspace with one copy of the made-up repository, made as ONE."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    handle = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(handle, WorkspaceHandle), handle
    return workspace, handle


def test_the_newest_change_is_shown_with_its_hidden_characters(
    tmp_path: Path,
) -> None:
    workspace, handle = made(tmp_path)
    assert shown(workspace, ONE) == (
        0,
        f"No save of workspace {ONE} has run yet.\n",
        "",
    )
    assert not isinstance(asyncio.run(workspace.diff(ONE, AT)), Failure)
    said = f"Workspace {ONE} changes nothing from its base.\n"
    assert shown(workspace, ONE) == (0, said, "")
    # A right-to-left mark and a zero-width space, which no reader sees.
    (Path(handle.folder) / "notes.txt").write_text("pay\u202e later\u200b\n")
    assert not isinstance(asyncio.run(workspace.diff(ONE, AT)), Failure)
    code, out, err = shown(workspace, ONE)
    assert (code, err) == (0, "")
    assert "+pay⟨U+202E⟩ later⟨U+200B⟩" in out
    assert "\u202e" not in out and "\u200b" not in out
    assert "notes.txt" in out
    assert DIFF_CUT not in out


ONE_LINE = Snapshot(
    commit="c" * 40,
    tree="d" * 40,
    files=(ChangedFile("notes.txt", "added", 1, 0, 9),),
    added=1,
    removed=0,
    diff_text="+one line\n",
    diff_cut=False,
    problem=None,
    not_plain_python=(),
)


def test_a_cut_diff_says_so_on_a_line_after_what_it_shows(tmp_path: Path) -> None:
    cut = dataclasses.replace(ONE_LINE, diff_cut=True)
    assert shown(SavedWorkspace(tmp_path, cut), ONE) == (
        0,
        f"+one line\n{DIFF_CUT}\n",
        "",
    )
    # A cut in the middle of a line still leaves the note a line of its own.
    cut = dataclasses.replace(cut, diff_text="+one li")
    assert shown(SavedWorkspace(tmp_path, cut), ONE) == (
        0,
        f"+one li\n{DIFF_CUT}\n",
        "",
    )


def test_a_save_that_did_not_go_through_says_why_with_its_hidden_characters_shown(
    tmp_path: Path,
) -> None:
    refused = dataclasses.replace(
        ONE_LINE,
        commit=None,
        tree=None,
        files=(),
        diff_text="",
        problem="A link\u200b.",
    )
    workspace = SavedWorkspace(tmp_path, refused)
    said = f"The newest save of workspace {ONE} did not go through: A link⟨U+200B⟩.\n"
    assert shown(workspace, ONE) == (0, said, "")


def test_an_empty_file_added_is_a_change(tmp_path: Path) -> None:
    workspace, handle = made(tmp_path)
    (Path(handle.folder) / "empty.txt").write_bytes(b"")
    assert not isinstance(asyncio.run(workspace.diff(ONE, AT)), Failure)
    code, out, err = shown(workspace, ONE)
    assert (code, err) == (0, "")
    assert "empty.txt" in out
    assert "changes nothing" not in out


def test_an_id_that_breaks_the_rule_or_names_no_workspace_is_refused(
    tmp_path: Path,
) -> None:
    workspace, _ = made(tmp_path)
    said = "The workspace id '../records/x' breaks the id rule.\n"
    assert shown(workspace, "../records/x") == (1, "", said)
    other = "w" + "2" * 16
    said = f"Workspace {other} was not made by the harness.\n"
    assert shown(workspace, other) == (1, "", said)


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (["diff"], "lamplighter code diff needs a workspace id."),
        (
            ["diff", ONE, "--private"],
            "lamplighter code diff takes no --base or --private.",
        ),
        (["list", ONE], "lamplighter code list takes no workspace id."),
        (["shop", ONE], "lamplighter code shop takes no workspace id."),
    ],
)
def test_main_refuses_words_that_do_not_fit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], words: list[str], said: str
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    assert main(["--config", str(settings), "code", *words]) == 2
    assert capsys.readouterr().err == f"{said}\n"


def test_main_refuses_code_diff_with_no_code_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_for(tmp_path)
    settings.write_text(without_coding(settings.read_text()))
    put_in_use(settings)
    assert main(["--config", str(settings), "code", "diff", ONE]) == 1
    assert capsys.readouterr().err == f"{NO_CODE_SETTINGS}\n"


def test_main_shows_the_diff_of_the_workspace_named(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    with_code = coded(tmp_path, "2.47.1")

    async def active(*_: object) -> Config:
        return with_code

    monkeypatch.setattr(main_module, "active_config", active)
    # No copy is made, so the id named reaches the copies' records and is
    # not found there.
    assert main(["--config", str(settings), "code", "diff", ONE]) == 1
    assert capsys.readouterr() == (
        "",
        f"Workspace {ONE} was not made by the harness.\n",
    )
