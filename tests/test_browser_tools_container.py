"""The browser's tools over the real images and made-up pages: what each call does."""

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
from lamplighter.ports import Failure, JsonObject, Plan, ToolResult
from tests.made_up_keychain import MadeUpKeychain
from tests.test_browser_reader_start import SETTINGS, runner

pytestmark = pytest.mark.container

PAGES = Path(__file__).parent / "browser_pages"
SHOP = "http://shop.fixture.invalid/"
SPECS = "http://shop.fixture.invalid/specs.html"

type Scene = Callable[[BrowserTools], Awaitable[None]]


def readable_pages(tmp_path: Path, extra: Path | None = None) -> Path:
    # Docker reads the pages as another user, so the copy is made readable.
    copy = tmp_path / "pages"
    shutil.copytree(PAGES, copy)
    if extra is not None:
        shutil.copytree(extra, copy / extra.name)
    tmp_path.chmod(0o755)
    for folder, _, files in os.walk(copy):
        Path(folder).chmod(0o755)
        for name in files:
            (Path(folder) / name).chmod(0o644)
    return copy


def with_tools(tmp_path: Path, scene: Scene, extra: Path | None = None) -> Path:
    """Run a scene with one reader's tools, close them, and give the guard's log.

    `extra` is a folder of another made-up host's pages to serve beside the
    shop's.
    """
    docker = runner(tmp_path)
    log = tmp_path / "requests.jsonl"
    # A reader with no site never reads the Keychain.
    asked = MadeUpKeychain()
    place = ReaderPlace(
        settings=SETTINGS,
        mode=Fixture(readable_pages(tmp_path, extra)),
        docker=docker,
        leftovers=Leftovers(),
        clock=SystemClock(),
        ids=SystemIds(),
        owner=os.getpid(),
        token=uuid.uuid4().hex[:12],
        client_version="0",
        log_path=lambda unique: log,
        secrets=asked,
    )
    tools = BrowserTools(SETTINGS, None, browser_opener(place, None), SystemClock())

    async def run() -> list[str]:
        try:
            await scene(tools)
        finally:
            await tools.close()
        return await left_of(docker, place)

    assert asyncio.run(run()) == []
    assert asked.asked == []
    return log


async def left_of(docker: object, place: ReaderPlace) -> list[str]:
    # Every container and network of this process's token that is still there.
    del docker
    found = await place.docker.run(
        [
            "ps",
            "-a",
            "--filter",
            f"label=lamplighter.browser.run={place.token}",
            "--format",
            "{{.Names}}",
        ]
    )
    networks = await place.docker.run(
        [
            "network",
            "ls",
            "--filter",
            f"label=lamplighter.browser.run={place.token}",
            "--format",
            "{{.Name}}",
        ]
    )
    return [name for name in (found.output + networks.output).split("\n") if name]


def page(result: ToolResult | Failure) -> str:
    assert isinstance(result, ToolResult) and not result.is_error, result
    return result.text


def ref_of(text: str, start: str) -> str:
    line = next(line for line in text.split("\n") if line.lstrip().startswith(start))
    return line.split("[ref=")[1].split("]")[0]


def press_of(
    text: str, start: str, element: str, within: str, page_url: str
) -> JsonObject:
    return {
        "ref": ref_of(text, start),
        "element": element,
        "within": within,
        "page": page_url,
        "fields": [],
    }


async def pressed(tools: BrowserTools, arguments: JsonObject) -> ToolResult | Failure:
    plan = await tools.plan("browser_press", arguments)
    if not isinstance(plan, Plan):
        return plan
    return await tools.apply("browser_press", arguments, plan)


def test_an_open_a_follow_and_a_back_read_pages_and_reach_only_their_host(
    tmp_path: Path,
) -> None:
    said: list[str] = []

    async def scene(tools: BrowserTools) -> None:
        shop = page(await tools.call("browser_open", {"url": SHOP}))
        specs_ref = ref_of(shop, '- link "Specs"')
        said.append(shop)
        said.append(page(await tools.call("browser_follow", {"ref": specs_ref})))
        said.append(page(await tools.call("browser_back", {})))
        said.append(page(await tools.call("browser_find", {"text": "lamp"})))

    log = with_tools(tmp_path, scene)
    shop, specs, back, found = said
    assert shop.startswith(f"Page: {SHOP}\nTitle: Made-up shop\nSnapshot:\n")
    assert specs.startswith("Followed e") and f"Page: {SPECS}" in specs
    assert "Power: 40 W" in specs
    assert back.startswith(f"Page: {SHOP}")
    assert "Desk lamp" in found
    logged = [json.loads(line) for line in log.read_text().splitlines()]
    hosts = {line.get("host") for line in logged if "host" in line}
    assert hosts == {"shop.fixture.invalid"}


def test_a_press_runs_once_on_its_row_and_not_after_the_rows_are_redrawn(
    tmp_path: Path,
) -> None:
    said: list[ToolResult | Failure] = []

    async def scene(tools: BrowserTools) -> None:
        shop = page(await tools.call("browser_open", {"url": SHOP}))
        first_buy = press_of(shop, '- button "Buy"', "Buy", "Desk lamp", SHOP)
        wrong_row = {**first_buy, "within": "Floor lamp"}
        said.append(await pressed(tools, wrong_row))
        plan = await tools.plan("browser_press", first_buy)
        assert isinstance(plan, Plan), plan
        sort = press_of(shop, '- button "Sort"', "Sort", "", SHOP)
        said.append(await pressed(tools, sort))
        said.append(await tools.apply("browser_press", first_buy, plan))
        said.append(await pressed(tools, {**first_buy, "within": "Floor lamp"}))

    with_tools(tmp_path, scene)
    wrong_row, sorted_rows, after_redraw, bought = said
    assert isinstance(wrong_row, ToolResult) and wrong_row.effect == "none"
    assert 'is within "Desk lamp", not "Floor lamp"' in wrong_row.text
    assert isinstance(sorted_rows, ToolResult) and sorted_rows.effect == "done"
    assert isinstance(after_redraw, ToolResult) and after_redraw.effect == "none"
    assert 'is within "Floor lamp", not "Desk lamp"' in after_redraw.text
    assert isinstance(bought, ToolResult) and bought.effect == "done"
    assert f"Page: {SPECS}" in bought.text


def test_a_press_sends_the_typed_form_and_is_refused_when_a_field_is_left_out(
    tmp_path: Path,
) -> None:
    said: list[ToolResult | Failure] = []

    async def scene(tools: BrowserTools) -> None:
        shop = page(await tools.call("browser_open", {"url": SHOP}))
        note = {
            "ref": ref_of(shop, '- textbox "Note"'),
            "field": "Note",
            "text": "made-up",
        }
        typed = page(await tools.call("browser_type", note))
        said.append(ToolResult(typed, False, "none"))
        moved = {
            **press_of(typed, '- button "Move"', "Move", "", SHOP),
            "fields": [note],
        }
        after_move = await pressed(tools, moved)
        said.append(after_move)
        moved_url = "http://shop.fixture.invalid/moved.html"
        send = press_of(page_text(after_move), '- button "Send"', "Send", "", moved_url)
        said.append(await pressed(tools, send))
        said.append(await pressed(tools, {**send, "fields": [note]}))

    with_tools(tmp_path, scene)
    typed, moved, left_out, sent = said
    assert '"text": "made-up"' in page_text(typed)
    # A script's change of address keeps the document, so the typed field stays.
    assert "Page: http://shop.fixture.invalid/moved.html" in page_text(moved)
    assert 'Typed on this page: [{"field": "Note"' in page_text(moved)
    assert isinstance(left_out, ToolResult) and left_out.effect == "none"
    assert "fields does not hold exactly the fields typed on this page" in left_out.text
    assert isinstance(sent, ToolResult) and sent.effect == "done"
    assert "Title: Sent" in sent.text


def page_text(result: ToolResult | Failure) -> str:
    assert isinstance(result, ToolResult), result
    return result.text


def test_a_field_the_page_changed_refuses_the_press(tmp_path: Path) -> None:
    said: list[ToolResult | Failure] = []

    async def scene(tools: BrowserTools) -> None:
        shop = page(await tools.call("browser_open", {"url": SHOP}))
        note = {
            "ref": ref_of(shop, '- textbox "Note"'),
            "field": "Note",
            "text": "made-up",
        }
        typed = page(await tools.call("browser_type", note))
        change = {
            **press_of(typed, '- button "Change note"', "Change note", "", SHOP),
            "fields": [note],
        }
        said.append(await pressed(tools, change))
        send = press_of(typed, '- button "Send"', "Send", "", SHOP)
        said.append(await pressed(tools, {**send, "fields": [note]}))

    with_tools(tmp_path, scene)
    changed, refused = said
    assert isinstance(changed, ToolResult) and changed.effect == "done"
    assert isinstance(refused, ToolResult) and refused.effect == "none"
    assert 'the field "Note" at' in refused.text and "no longer holds" in refused.text


def test_a_dialog_a_tab_and_a_download_are_cleared_and_said(tmp_path: Path) -> None:
    said: list[str] = []

    async def scene(tools: BrowserTools) -> None:
        shop = page(await tools.call("browser_open", {"url": SHOP}))
        tab = press_of(
            shop, '- button "Open specs in a tab"', "Open specs in a tab", "", SHOP
        )
        said.append(page_text(await pressed(tools, tab)))
        download = press_of(shop, '- link "Price list"', "Price list", "", SHOP)
        said.append(page_text(await pressed(tools, download)))
        remind = press_of(shop, '- button "Remind me"', "Remind me", "", SHOP)
        said.append(page_text(await pressed(tools, remind)))
        await asyncio.sleep(2.5)
        # The timer's dialog is open now, so the open must clear it first.
        said.append(page(await tools.call("browser_open", {"url": SPECS})))

    with_tools(tmp_path, scene)
    tab, download, reminded, opened = said
    assert "dialog" not in reminded
    assert f"The page opened a tab, which was closed: Lamp specs ({SPECS})" in tab
    assert 'Downloaded "' in download and "lamp,price\ndesk,42" in download
    assert "made-up name" in download
    assert (
        'The page showed an alert dialog, which was dismissed: "Made-up timer note"'
        in opened
    )
    assert f"Page: {SPECS}" in opened


def test_a_long_page_is_read_in_parts_that_join(tmp_path: Path) -> None:
    long_page = tmp_path / "long" / "long.fixture.invalid"
    long_page.mkdir(parents=True)
    rows = "".join(f"<p>Made-up line {n} {'x' * 60}</p>" for n in range(800))
    (long_page / "index.html").write_text(f"<title>Long</title>{rows}")
    texts: list[str] = []

    async def scene(tools: BrowserTools) -> None:
        first = page(
            await tools.call("browser_open", {"url": "http://long.fixture.invalid/"})
        )
        texts.append(first)
        parts = int(first.split("This page has ")[1].split(" ")[0])
        for part in range(2, parts + 1):
            texts.append(page(await tools.call("browser_look", {"part": part})))

    with_tools(tmp_path, scene, extra=long_page)
    assert len(texts) > 1
    assert all(len(text) <= SETTINGS.result_cap_chars for text in texts)
    joined = "".join(
        t.split("Snapshot:\n", 1)[1].split("\nThis page has ")[0] for t in texts
    )
    assert joined.count("Made-up line") == 800
