"""A folder you opened on a real Mac: its search's wall, and its name on the disk."""

import asyncio
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.config import load_config
from lamplighter.app.folder_handles import path_on_disk
from lamplighter.app.main import tools_in_folders
from lamplighter.ports import ToolResult
from tests.test_config import SETTINGS
from tests.tooling_kit import with_tool_folders

pytestmark = pytest.mark.sandbox


@pytest.fixture
def root() -> Iterator[Path]:
    # In your home folder, which the wall closes but for the folder searched.
    made = Path.home().resolve() / f"lamplighter-folder-test-{os.getpid()}"
    (made / "Taxes").mkdir(parents=True)
    try:
        yield made
    finally:
        shutil.rmtree(made)


def test_a_search_in_an_open_folder_runs_and_leaves_hidden_files_out(
    root: Path,
) -> None:
    config = with_tool_folders(load_config(SETTINGS), root / "store")
    for folder in (config.store.dir, config.tools.scratch_dir):
        Path(folder).mkdir()
    # The app makes these two as it starts, and the wall's self-test writes there.
    for name in ("home", "tmp"):
        Path(config.tools.scratch_dir, name).mkdir()
    (root / "Taxes" / "a.txt").write_text("made-up words\n")
    (root / "Taxes" / ".env").write_text("made-up words of a program\n")
    blobs = InMemoryBlobStore(1_000_000)
    on = tools_in_folders(config, SystemClock(), closed_web(), blobs)
    with on(str(root / "Taxes")) as tools:
        content = asyncio.run(tools.call("search_files", {"pattern": "words"}))
        names = asyncio.run(
            tools.call("search_files", {"pattern": "*", "target": "names"})
        )
    assert isinstance(content, ToolResult) and isinstance(names, ToolResult)
    assert content.text == "1 matching lines in 1 files.\na.txt:1: made-up words"
    assert "a.txt" in names.text and ".env" not in names.text


def test_a_folder_is_named_as_the_disk_names_it(root: Path) -> None:
    given = str(root / "tAXES")
    if not os.path.exists(given):
        pytest.skip("this disk takes two spellings for two names")
    assert path_on_disk(given) == str(root / "Taxes")
