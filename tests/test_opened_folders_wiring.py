"""What a session's tools reach once you opened a folder, as the service builds them."""

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.main import builtin_tooling, tools_in_folders
from lamplighter.app.open_folder_tool import OPEN_FOLDER
from lamplighter.app.opened_folders import ToolsOn, UndoInFolders
from lamplighter.app.service import never_opened
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.core.disk_folders import LAMPLIGHTERS_OWN
from lamplighter.ports import (
    ActChange,
    BlobStore,
    DiskFolder,
    Failure,
    Plan,
    ToolResult,
)
from tests.opened_kit import AT, NEW, OLD
from tests.service_kit import Served, answers, served
from tests.test_service_jobs import both_toolings


@pytest.fixture
def made(short_tmp: Path, monkeypatch: pytest.MonkeyPatch) -> Served:
    # The folders of a test lie in its own home folder, and never in yours.
    monkeypatch.setenv("HOME", str(short_tmp.resolve()))
    made = served(short_tmp, answers)
    work = SharedWorkFolder(made.config.tools.work_dir)

    def tooling(config: Config, blobs: BlobStore) -> Tooling:
        return builtin_tooling(config, made.clock, closed_web(), work)(blobs)

    def folder_tools(config: Config, blobs: BlobStore) -> ToolsOn:
        return tools_in_folders(config, made.clock, closed_web(), blobs)

    parts = replace(made.parts, tooling=tooling, folder_tools=folder_tools)
    return replace(made, parts=parts)


def test_both_kinds_of_session_reach_a_folder_you_opened(
    made: Served, short_tmp: Path
) -> None:
    yours = short_tmp.resolve() / "Documents" / "Taxes"
    yours.mkdir(parents=True)
    (yours / "a.txt").write_text(OLD)
    given = {"path": "~/Documents/Taxes/a.txt", "content": NEW}

    async def used() -> None:
        opened, *toolings = both_toolings(made)
        for tooling in toolings:
            assert OPEN_FOLDER in [
                each.spec.name for each in tooling.tools.list_tools()
            ]
            assert isinstance(tooling.undoer, UndoInFolders)
            assert isinstance(await tooling.tools.plan("write_file", given), ToolResult)
        folder = DiskFolder(str(yours), "change", AT)
        saved = await opened.acts.save(None, ActChange(open_on_disk=(folder,)))
        assert not isinstance(saved, Failure)
        for tooling in toolings:
            read = await tooling.tools.call("read_file", given)
            assert isinstance(read, ToolResult) and OLD.strip() in read.text
            assert isinstance(await tooling.tools.plan("write_file", given), Plan)
            tooling.close()

    asyncio.run(used())


def test_lamplighters_own_folders_are_never_asked_for(
    made: Served, short_tmp: Path
) -> None:
    home = short_tmp.resolve()
    config = made.config
    closed = never_opened(config, home)
    assert config.code is not None
    for own in (
        config.code.dir,
        config.checks.scratch_dir,
        config.tools.scratch_dir,
        config.store.dir,
        config.checkout,
        str(home / "lamplighter-models"),
    ):
        assert own in closed
    models = home / "lamplighter-models" / "llama"
    models.mkdir(parents=True)
    _, ordinary, _ = both_toolings(made)
    asked = {"path": str(models), "access": "change"}
    refused = asyncio.run(ordinary.tools.plan(OPEN_FOLDER, asked))
    assert refused == ToolResult(LAMPLIGHTERS_OWN, True, "none")
