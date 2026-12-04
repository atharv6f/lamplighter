"""A reader starts with the real images, reads a made-up page, and leaves nothing."""

import asyncio
import dataclasses
import ipaddress
import json
import os
import re
import shutil
import signal
import subprocess
import uuid
from pathlib import Path

import pytest

from lamplighter.adapters.browser import reader_start
from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.browser.leftovers import Leftovers
from lamplighter.adapters.browser.reader_start import (
    NEEDED_TOOLS,
    NO_IMAGE,
    NO_TOOLS,
    Reader,
    StartPlan,
    close_made,
    start,
)
from lamplighter.adapters.browser.run_lines import (
    Fixture,
    labels,
    names_for,
    network_argv,
)
from lamplighter.adapters.browser.settings import BrowserSettings
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.adapters.system_clock import SystemClock

pytestmark = pytest.mark.container

BROWSER = Path(__file__).parents[1] / "src/lamplighter/adapters/browser"
DOCKER = shutil.which("docker") or "/usr/local/bin/docker"
# The images the design pins, which CI's container job pulls first.
SETTINGS = BrowserSettings(
    image="mcr.microsoft.com/playwright/mcp@sha256:"
    "2dfc17e08e8db54678ec965ce9ffb4100be0aa68135774d761bac9035ceb6668",
    guard_image="python:3.13-slim-bookworm@sha256:"
    "f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3",
    result_cap_chars=12_000,
    page_seconds=30,
    action_ms=5_000,
    life_minutes=10,
    net_cap_mb=200,
    restarts=2,
    chromium_sandbox=True,
    docker=DOCKER,
    node="/usr/bin/node",
    refused_networks=(),
    sites=(),
)
TOKEN = uuid.uuid4().hex[:12]
NETWORK_FACTS = "{{.EnableIPv6}} {{range .IPAM.Config}}{{.Subnet}}{{end}}"
# Prints each interface's IPv4 address, one a line, with no tool the
# guard's image lacks. 0x8915 is Linux's SIOCGIFADDR.
OWN_ADDRESSES = """
import fcntl, socket, struct
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for _, name in socket.if_nameindex():
    asked = struct.pack("256s", name[:15].encode())
    try:
        print(socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, asked)[20:24]))
    except OSError:
        pass
"""
# A made-up order form whose fields Chromium's autofill would describe to
# Google, if it were let.
INDEX = """<title>Made-up shop</title><h1>Made-up lamps</h1>
<form action="/done.html"><label>Full name <input autocomplete="name"></label>
<label>Email <input type="email" autocomplete="email"></label>
<label>Street address <input autocomplete="street-address"></label>
<button>Order</button></form>"""


def plan(pages: Path, settings: BrowserSettings = SETTINGS) -> StartPlan:
    return StartPlan(
        settings=settings,
        mode=Fixture(pages),
        names=names_for(uuid.uuid4().hex[:12]),
        tied_to=tuple(labels(os.getpid(), TOKEN)),
        guard_path=BROWSER / "egress_guard.py",
        seccomp_path=BROWSER / "seccomp.json",
        client_version="0",
    )


@pytest.fixture
def pages(tmp_path: Path) -> Path:
    shop = tmp_path / "pages" / "shop.fixture.invalid"
    shop.mkdir(parents=True)
    (shop / "index.html").write_text(INDEX)
    (shop / "done.html").write_text("<title>Ordered</title><p>Made-up thanks</p>")
    # Docker reads the pages as another user, so they must be readable.
    for folder in (tmp_path, tmp_path / "pages", shop):
        folder.chmod(0o755)
    for page in shop.iterdir():
        page.chmod(0o644)
    return tmp_path / "pages"


def runner(home: Path) -> DockerRunner:
    return DockerRunner(DOCKER, str(home), SystemClock(), 20)


async def left(docker: DockerRunner, made: StartPlan) -> list[str]:
    names = made.names
    found: list[str] = []
    for words in (
        ["ps", "-a", "--format", "{{.Names}}"],
        ["network", "ls", "--format", "{{.Name}}"],
    ):
        listed = (await docker.run(words)).output.split("\n")
        found += [n for n in listed if n in (names.guard, names.browser, names.network)]
    return found


async def lines_until_quiet(reader: Reader) -> list[dict[str, object]]:
    lines: list[dict[str, object]] = []
    while True:
        try:
            async with asyncio.timeout(1):
                line = await reader.guard_lines.readline()
        except TimeoutError:
            return lines
        lines.append(json.loads(line))


def text_of(result: dict[str, object] | SessionFailure) -> str:
    assert not isinstance(result, SessionFailure), result
    content = result["content"]
    assert isinstance(content, list)
    return "".join(str(part.get("text", "")) for part in content)  # type: ignore[union-attr]


def test_a_reader_reads_a_page_types_and_presses_and_reaches_no_other_host(
    tmp_path: Path, pages: Path
) -> None:
    docker = runner(tmp_path)
    plan_made = plan(pages)
    clock = SystemClock()

    async def run() -> tuple[str, str, list[dict[str, object]], list[str]]:
        leftovers = Leftovers()
        reader = await start(plan_made, docker, leftovers, clock)
        assert isinstance(reader, Reader), reader
        try:
            page, after = await type_and_press(reader)
            logged = await lines_until_quiet(reader)
        finally:
            await close_made(reader.made, docker, leftovers, clock)
        assert leftovers.held() == frozenset()
        return page, after, logged, await left(docker, plan_made)

    page, after, logged, remaining = asyncio.run(run())
    assert 'heading "Made-up lamps"' in page
    assert "- Page Title: Made-up shop" in page
    assert "- Page Title: Ordered" in after
    assert [(line["event"], line["path"]) for line in logged] == [
        ("page", "/"),
        ("missing", "/favicon.ico"),
        ("page", "/done.html"),
    ]
    # Chromium asks no host of its own, at its start or of a form.
    assert {line["host"] for line in logged} == {"shop.fixture.invalid"}
    assert logged[0]["bytes"] == len(INDEX.encode())
    assert remaining == []


async def type_and_press(reader: Reader) -> tuple[str, str]:
    session = reader.session
    await session.call_tool(
        "browser_navigate", {"url": "http://shop.fixture.invalid/"}, 60
    )
    page = text_of(await session.call_tool("browser_snapshot", {}, 60))
    for name, text in (("Full name", "Ada Made-up"), ("Email", "ada@made-up.invalid")):
        found = re.search(rf'textbox "{name}" \[ref=(\w+)\]', page)
        assert found is not None, page
        typed = {"target": found[1], "element": name, "text": text}
        text_of(await session.call_tool("browser_type", typed, 60))
    order = re.search(r'button "Order" \[ref=(\w+)\]', page)
    assert order is not None
    pressed = {"target": order[1], "element": "Order"}
    text_of(await session.call_tool("browser_click", pressed, 60))
    # Long enough for autofill's calls, which go a moment after the press.
    await asyncio.sleep(3)
    after = text_of(await session.call_tool("browser_snapshot", {}, 60))
    return page, after


def test_a_missing_image_is_said_and_nothing_is_left(
    tmp_path: Path, pages: Path
) -> None:
    missing = dataclasses.replace(
        SETTINGS, image="made-up/not-pulled@sha256:" + "0" * 64
    )
    docker = runner(tmp_path)
    plan_made = plan(pages, missing)

    async def run() -> tuple[object, list[str]]:
        failed = await start(plan_made, docker, Leftovers(), SystemClock())
        return failed, await left(docker, plan_made)

    failed, remaining = asyncio.run(run())
    assert getattr(failed, "message", None) == NO_IMAGE
    assert remaining == []


@pytest.mark.parametrize("made_first", ["network", "guard", "browser"])
def test_a_start_cancelled_part_way_leaves_nothing(
    tmp_path: Path, pages: Path, made_first: str
) -> None:
    # The cancel comes as soon as the start has made this one thing, and a
    # second one while the close runs, as a parent that is stopped twice.
    # The close is shielded, so it goes on to its end after both.
    docker = runner(tmp_path)
    plan_made = plan(pages)
    name = getattr(plan_made.names, made_first)

    async def run() -> list[str]:
        task = asyncio.ensure_future(
            start(plan_made, docker, Leftovers(), SystemClock())
        )
        while name not in await left(docker, plan_made):
            assert not task.done(), task.result()
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        remaining = await left(docker, plan_made)
        for _ in range(300):
            if not remaining:
                break
            await asyncio.sleep(0.1)
            remaining = await left(docker, plan_made)
        return remaining

    assert asyncio.run(run()) == []


def test_chromiums_own_sandbox_is_on_inside_the_container(
    tmp_path: Path, pages: Path
) -> None:
    docker = runner(tmp_path)
    clock = SystemClock()

    async def run() -> str:
        leftovers = Leftovers()
        reader = await start(plan(pages), docker, leftovers, clock)
        assert isinstance(reader, Reader), reader
        try:
            session = reader.session
            await session.call_tool("browser_navigate", {"url": "chrome://sandbox"}, 60)
            return text_of(await session.call_tool("browser_snapshot", {}, 60))
        finally:
            await close_made(reader.made, docker, leftovers, clock)

    status = asyncio.run(run())
    assert 'cell "Seccomp-BPF sandbox" [ref=e14]\n      - cell "Yes"' in status
    assert "You are adequately sandboxed." in status


def test_a_guard_that_does_not_listen_fails_the_start_and_leaves_nothing(
    tmp_path: Path, pages: Path
) -> None:
    silent = tmp_path / "silent_guard.py"
    silent.write_text('import time\nprint(\'{"event": "other"}\', flush=True)\n')
    silent.chmod(0o644)
    docker = runner(tmp_path)
    plan_made = dataclasses.replace(plan(pages), guard_path=silent)

    async def run() -> tuple[object, list[str]]:
        failed = await start(plan_made, docker, Leftovers(), SystemClock())
        return failed, await left(docker, plan_made)

    failed, remaining = asyncio.run(run())
    assert getattr(failed, "message", None) == "The browser's guard did not start."
    assert remaining == []


def test_an_image_without_a_needed_tool_fails_the_start_and_leaves_nothing(
    tmp_path: Path, pages: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    needed = {**NEEDED_TOOLS, "browser_made_up": frozenset[str]()}
    monkeypatch.setattr(reader_start, "NEEDED_TOOLS", needed)
    docker = runner(tmp_path)
    plan_made = plan(pages)

    async def run() -> tuple[object, list[str]]:
        failed = await start(plan_made, docker, Leftovers(), SystemClock())
        return failed, await left(docker, plan_made)

    failed, remaining = asyncio.run(run())
    assert getattr(failed, "message", None) == NO_TOOLS
    assert remaining == []


def test_a_close_removes_containers_that_no_longer_answer(
    tmp_path: Path, pages: Path
) -> None:
    # Paused, the browser and the guard answer no end of input, as a hung
    # Chromium would not, and with their clients killed no signal reaches
    # them either, so only the removal ends them.
    docker = runner(tmp_path)
    plan_made = plan(pages)
    clock = SystemClock()

    async def run() -> list[str]:
        leftovers = Leftovers()
        reader = await start(plan_made, docker, leftovers, clock)
        assert isinstance(reader, Reader), reader
        names = plan_made.names
        paused = await docker.run(["pause", names.browser, names.guard])
        assert paused.ok, paused.error
        for name in (names.browser, names.guard):
            clients = subprocess.run(
                ["pgrep", "-f", "--", f"--name {name} "], capture_output=True, text=True
            ).stdout.split()
            assert clients, name
            for client in clients:
                os.kill(int(client), signal.SIGKILL)
        await close_made(reader.made, docker, leftovers, clock)
        assert leftovers.held() == frozenset()
        return await left(docker, plan_made)

    assert asyncio.run(run()) == []


def test_the_machine_docker_runs_on_has_no_address_on_a_readers_network() -> None:
    names = names_for(uuid.uuid4().hex[:12])
    network = [DOCKER, "network"]
    subprocess.run(
        [DOCKER, *network_argv(names, labels(os.getpid(), TOKEN))], check=True
    )
    try:
        found = subprocess.run(
            [*network, "inspect", names.network, "--format", NETWORK_FACTS],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        # A container on the host's network is in the namespace of the
        # machine Docker runs on: this one, or Docker Desktop's VM.
        listed = subprocess.run(
            [DOCKER, "run", "--rm", "--network", "host", SETTINGS.guard_image]
            + ["python", "-c", OWN_ADDRESSES],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout.split()
    finally:
        subprocess.run([*network, "rm", "-f", names.network], capture_output=True)
    ipv6, subnet = found
    assert ipv6 == "false"
    assert listed, "the machine's addresses could not be read"
    inside = [
        a for a in listed if ipaddress.ip_address(a) in ipaddress.ip_network(subnet)
    ]
    assert inside == []
