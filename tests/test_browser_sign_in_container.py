"""A sign-in loaded into the real browser: the page sees it, no result shows it.

A sign-in that the browser does not take, and a cancel while the
Keychain is read, each leave nothing of the start behind.
"""

import asyncio
import json
import os
import threading
import uuid
from pathlib import Path

import pytest

from lamplighter.adapters.browser.leftovers import Leftovers
from lamplighter.adapters.browser.provider import BrowserTools
from lamplighter.adapters.browser.reader_browser import ReaderPlace, browser_opener
from lamplighter.adapters.browser.run_lines import Fixture
from lamplighter.adapters.browser.settings import Site
from lamplighter.adapters.browser.sign_ins import encode, sign_in_items
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.adapters.system_ids import SystemIds
from lamplighter.ports import Failure, JsonObject, Secret, ToolResult
from tests.made_up_keychain import MadeUpKeychain
from tests.test_browser_reader_start import SETTINGS, runner
from tests.test_browser_tools_container import left_of, readable_pages

pytestmark = pytest.mark.container

# The made-up pages are served over plain http, so the site's origin is too:
# a sign-in is cut to its site's origins when it is read.
SITE = Site("shop", ("http://shop.fixture.invalid",), True)
ACCOUNT = "http://shop.fixture.invalid/account.html"
COOKIE_VALUE = "made-up-cookie-value"
STORED_VALUE = "made-up-stored-value"


def cookie(**changed: str | bool | float) -> JsonObject:
    made: JsonObject = {
        "name": "made_up",
        "value": COOKIE_VALUE,
        "domain": "shop.fixture.invalid",
        "path": "/",
        "expires": -1,
        "httpOnly": False,
        "secure": False,
        "sameSite": "Lax",
    }
    return {**made, **changed}


def keychain_with(made_cookie: JsonObject) -> MadeUpKeychain:
    state: JsonObject = {
        "cookies": [made_cookie],
        "origins": [
            {
                "origin": "http://shop.fixture.invalid",
                "localStorage": [{"name": "made_up", "value": STORED_VALUE}],
            }
        ],
    }
    keychain = MadeUpKeychain()
    for name, value in sign_in_items(SITE, encode(state)):
        keychain.items[name] = value
    return keychain


def place_for(tmp_path: Path, keychain: MadeUpKeychain) -> ReaderPlace:
    return ReaderPlace(
        settings=SETTINGS,
        mode=Fixture(readable_pages(tmp_path)),
        docker=runner(tmp_path),
        leftovers=Leftovers(),
        clock=SystemClock(),
        ids=SystemIds(),
        owner=os.getpid(),
        token=uuid.uuid4().hex[:12],
        client_version="0",
        log_path=lambda unique: tmp_path / "requests.jsonl",
        secrets=keychain,
    )


def test_a_loaded_sign_in_reaches_the_page_and_is_hidden_in_the_result(
    tmp_path: Path,
) -> None:
    place = place_for(tmp_path, keychain_with(cookie()))
    # An open reader's tools over a signed-in browser, so the made-up page
    # can be opened over plain http.
    tools = BrowserTools(SETTINGS, None, browser_opener(place, SITE), SystemClock())

    async def run() -> tuple[ToolResult | Failure, list[str]]:
        try:
            opened = await tools.call("browser_open", {"url": ACCOUNT})
        finally:
            await tools.close()
        return opened, await left_of(place.docker, place)

    opened, left = asyncio.run(run())
    assert left == []
    assert isinstance(opened, ToolResult) and not opened.is_error, opened
    assert "Cookie: made_up=<sign-in value> Stored: <sign-in value>" in opened.text
    assert COOKIE_VALUE not in opened.text and STORED_VALUE not in opened.text
    logged = (tmp_path / "requests.jsonl").read_text()
    assert COOKIE_VALUE not in logged and STORED_VALUE not in logged
    hosts = {json.loads(line).get("host") for line in logged.splitlines()}
    assert hosts - {None} == {"shop.fixture.invalid"}


def test_a_sign_in_the_browser_does_not_take_ends_the_start(tmp_path: Path) -> None:
    place = place_for(tmp_path, keychain_with(cookie(sameSite="Made-up")))

    async def run() -> tuple[object, list[str]]:
        opened = await browser_opener(place, SITE)()
        if not isinstance(opened, Failure):
            await opened.close()
        return opened, await left_of(place.docker, place)

    opened, left = asyncio.run(run())
    assert left == []
    assert isinstance(opened, Failure) and opened.kind == "needs_user"
    assert opened.message == (
        "The sign-in to shop could not be read. Run lamplighter browser sign-in shop"
        " again."
    )


class HeldKeychain(MadeUpKeychain):
    """A made-up Keychain whose reads wait until they are let go."""

    def __init__(self) -> None:
        super().__init__()
        self.reading = threading.Event()
        self.let_go = threading.Event()

    def get(self, name: str) -> Secret | Failure:
        self.reading.set()
        self.let_go.wait(30)
        return super().get(name)


def test_a_cancel_while_the_keychain_is_read_leaves_nothing(tmp_path: Path) -> None:
    keychain = HeldKeychain()
    place = place_for(tmp_path, keychain)

    async def run() -> list[str]:
        opening = asyncio.ensure_future(browser_opener(place, SITE)())
        # A start takes a few seconds; one that never reads the Keychain
        # fails here rather than waiting for ever.
        for _ in range(600):
            if keychain.reading.is_set() or opening.done():
                break
            await asyncio.sleep(0.05)
        assert keychain.reading.is_set()
        opening.cancel()
        keychain.let_go.set()
        with pytest.raises(asyncio.CancelledError):
            await opening
        return await left_of(place.docker, place)

    assert asyncio.run(run()) == []
