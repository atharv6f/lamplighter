"""`lamplighter code diff`: a copy's newest change, with hidden characters shown."""

import asyncio
import io
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.app.code_commands import DIFF_CUT, CodeParts, show_diff
from lamplighter.app.main import main
from lamplighter.core import NO_CODE_SETTINGS
from lamplighter.ports import Failure, Snapshot, WorkspaceHandle
from tests.config_kit import put_in_use
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import parts_on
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
    (Path(handle.folder) / "notes.txt").write_text("pay‮ later​\n")
    assert not isinstance(asyncio.run(workspace.diff(ONE, AT)), Failure)
    code, out, err = shown(workspace, ONE)
    assert (code, err) == (0, "")
    assert "+pay⟨U+202E⟩ later⟨U+200B⟩" in out
    assert "‮" not in out and "​" not in out
    assert "notes.txt" in out
    assert DIFF_CUT not in out


def snapshot(**changed: object) -> Snapshot:
    """A made-up save of a one-line change, with `changed` in it."""
    fields: dict[str, object] = {
        "commit": "c" * 40,
        "tree": "d" * 40,
        "files": (),
        "added": 1,
        "removed": 0,
        "diff_text": "+one line\n",
        "diff_cut": False,
        "problem": None,
    }
    fields.update(changed)
    return Snapshot(**fields)  # pyright: ignore[reportArgumentType]


def test_a_cut_diff_says_so_after_what_it_shows(tmp_path: Path) -> None:
    workspace = SavedWorkspace(tmp_path, snapshot(diff_cut=True))
    assert shown(workspace, ONE) == (0, f"+one line\n{DIFF_CUT}\n", "")


def test_a_refused_save_says_why_with_its_hidden_characters_shown(
    tmp_path: Path,
) -> None:
    refused = snapshot(commit=None, tree=None, diff_text="", problem="A link​.")
    workspace = SavedWorkspace(tmp_path, refused)
    said = f"The newest save of workspace {ONE} was refused: A link⟨U+200B⟩.\n"
    assert shown(workspace, ONE) == (0, said, "")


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
    put_in_use(settings)
    assert main(["--config", str(settings), "code", "diff", ONE]) == 1
    assert capsys.readouterr().err == f"{NO_CODE_SETTINGS}\n"
