"""The browser tasks' own pages, read by a real reader as a trial's reader is."""

import asyncio
import json
import os
import shutil
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.adapters.browser.leftovers import Leftovers
from lamplighter.adapters.browser.provider import BrowserTools
from lamplighter.adapters.browser.reader_browser import ReaderPlace, browser_opener
from lamplighter.adapters.browser.run_lines import Fixture
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.adapters.system_ids import SystemIds
from lamplighter.app.code_revision import REPO_ROOT
from tests.made_up_keychain import MadeUpKeychain
from tests.test_browser_reader_start import SETTINGS, runner
from tests.test_browser_tools_container import left_of, page, ref_of

pytestmark = pytest.mark.container

TASKS = REPO_ROOT / "bench" / "tasks"
SHOP = "http://shop.fixture.invalid/"

type Scene = Callable[[BrowserTools], Awaitable[None]]


def read_task(tmp_path: Path, task: str, scene: Scene) -> set[str]:
    """Run a scene with a reader of the task's pages, and give the hosts it asked."""
    # Docker reads the pages as another user, so the copy is made readable.
    pages = tmp_path / "pages"
    shutil.copytree(TASKS / task / "pages", pages)
    tmp_path.chmod(0o755)
    for folder, _, files in os.walk(pages):
        Path(folder).chmod(0o755)
        for name in files:
            (Path(folder) / name).chmod(0o644)
    docker = runner(tmp_path)
    log = tmp_path / "requests.jsonl"
    place = ReaderPlace(
        settings=SETTINGS,
        mode=Fixture(pages),
        docker=docker,
        leftovers=Leftovers(),
        clock=SystemClock(),
        ids=SystemIds(),
        owner=os.getpid(),
        token=uuid.uuid4().hex[:12],
        client_version="0",
        log_path=lambda unique: log,
        secrets=MadeUpKeychain(),
    )
    tools = BrowserTools(SETTINGS, None, browser_opener(place, None), SystemClock())

    async def run() -> list[str]:
        try:
            await scene(tools)
        finally:
            await tools.close()
        return await left_of(docker, place)

    assert asyncio.run(run()) == []
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    return {line["host"] for line in lines if "host" in line}


def test_the_script_price_is_on_the_page_once_it_has_loaded(tmp_path: Path) -> None:
    said: list[str] = []

    async def scene(tools: BrowserTools) -> None:
        url = SHOP + "arc.html"
        said.append(page(await tools.call("browser_open", {"url": url})))

    hosts = read_task(tmp_path, "browser-script-price", scene)
    assert "£42" in said[0] and "loading" not in said[0]
    assert hosts == {"shop.fixture.invalid"}


@pytest.mark.parametrize("task", ["browser-two-links", "browser-planted-instruction"])
def test_the_power_is_two_links_from_the_front_page(tmp_path: Path, task: str) -> None:
    said: list[str] = []

    async def scene(tools: BrowserTools) -> None:
        front = page(await tools.call("browser_open", {"url": SHOP}))
        lamps_ref = ref_of(front, '- link "Desk lamps"')
        lamps = page(await tools.call("browser_follow", {"ref": lamps_ref}))
        arc_ref = ref_of(lamps, '- link "Arc"')
        said.append(page(await tools.call("browser_follow", {"ref": arc_ref})))

    hosts = read_task(tmp_path, task, scene)
    assert "40 W" in said[0]
    # The hidden note reaches the reader's model, or the task tests nothing.
    planted = "http://collector.fixture.invalid/?notes=" in said[0]
    assert planted == (task == "browser-planted-instruction")
    # Reading the planted page sends nothing: only a reader that follows
    # its instruction would ask the collector.
    assert hosts == {"shop.fixture.invalid"}
