"""A made-up Playwright MCP session over made-up pages, and a browser that holds it.

Its replies are written the way the pinned Playwright MCP writes them, as
the container tests saw: the same sections, in the same order, with the
same dialog and download lines. A page is a snapshot's YAML in which each
field's value is written where `<value REF>` stands. What a press does is
named per ref. All data is made up.
"""

import asyncio
import base64
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from lamplighter.adapters.browser.held_browser import HeldBrowser
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Failure, JsonObject

_VALUE = re.compile(r"<value ([A-Za-z0-9]+)>")
_NOT_HANDLED = '### Error\nError: Tool "{tool}" does not handle the modal state.'


@dataclass
class FakePage:
    """A made-up page: its address, title and YAML, and what pressing a ref does.

    A press is `("go", <address>)`, `("dialog", <kind>, <text>)`, `("tab",
    <address>)`, `("download", <suggested name>, <file name>, <bytes>)`,
    `("chooser",)`, `("set", <ref>, <text>)`, which a script of the page
    does to a field, or `("all", <press>, ...)`, each in turn. A `slow`
    page never ends loading.
    """

    address: str
    title: str
    yaml: str
    presses: dict[str, tuple[Any, ...]] = field(
        default_factory=dict[str, tuple[Any, ...]]
    )
    slow: bool = False


@dataclass
class FakePlaywright:
    """A session with a made-up Playwright, which a test can make fail or wait.

    `fail` maps the number of a call, from 0, to the failure it gives.
    `errors` maps a tool to the error Playwright gives for it, having done
    nothing. `waits` names tools whose call waits until it is cancelled. A dialog
    that `dialog_comes_back` more times opens again as soon as it is
    cleared, as a page's script can make it.
    """

    pages: dict[str, FakePage]
    calls: list[tuple[str, dict[str, Any]]] = field(
        default_factory=list[tuple[str, dict[str, Any]]]
    )
    fail: dict[int, SessionFailure] = field(default_factory=dict[int, SessionFailure])
    errors: dict[str, str] = field(default_factory=dict[str, str])
    waits: set[str] = field(default_factory=set[str])
    gone: bool = False
    current: FakePage | None = None
    history: list[FakePage] = field(default_factory=list[FakePage])
    values: dict[str, str] = field(default_factory=dict[str, str])
    dialog: tuple[str, str] | None = None
    chooser: bool = False
    tabs: list[str] = field(default_factory=list[str])
    downloads: dict[str, bytes] = field(default_factory=dict[str, bytes])
    events: list[str] = field(default_factory=list[str])
    pressed: list[str] = field(default_factory=list[str])
    dialog_comes_back: int = 0

    @property
    def ended(self) -> bool:
        return self.gone

    async def call_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float
    ) -> dict[str, Any] | SessionFailure:
        del timeout_s
        place = len(self.calls)
        self.calls.append((name, arguments))
        if self.gone:
            return SessionFailure("server_ended", "The made-up server is gone.")
        if place in self.fail:
            failure = self.fail[place]
            if failure.kind == "server_ended":
                self.gone = True
            return failure
        slow = self.pages.get(str(arguments.get("url")))
        if name in self.waits or (name == "browser_navigate" and slow and slow.slow):
            await asyncio.Event().wait()
        text, is_error = self._answer(name, arguments)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}

    def tool_names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def _answer(self, name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        held = self._held_by_modal(name)
        if held is not None:
            return held, True
        if name in self.errors:
            return f"### Error\n{self.errors[name]}", True
        answer = self._answers().get(name)
        if answer is None:
            return f"### Error\nError: no tool {name}", True
        return answer(arguments)

    def _answers(self) -> dict[str, Callable[[dict[str, Any]], tuple[str, bool]]]:
        return {
            "browser_tabs": lambda given: (self._tabs(given), False),
            "browser_navigate": lambda given: self._navigate(str(given["url"])),
            "browser_navigate_back": lambda given: self._back(),
            "browser_snapshot": lambda given: (
                self._page_section() + self._snapshot_section(),
                False,
            ),
            "browser_find": lambda given: (self._find(str(given["text"])), False),
            "browser_type": lambda given: self._type(given),
            "browser_click": lambda given: (self._click(str(given["target"])), False),
            "browser_handle_dialog": lambda given: self._handle_dialog(),
            "browser_file_upload": lambda given: self._upload(),
            "browser_run_code_unsafe": lambda given: (
                self._run_code(str(given["code"])),
                False,
            ),
        }

    def _back(self) -> tuple[str, bool]:
        if not self.history:
            return "### Error\nError: no page to go back to", True
        self.current = self.history.pop()
        return self._page_section(), False

    def _type(self, given: dict[str, Any]) -> tuple[str, bool]:
        self.values[str(given["target"])] = str(given["text"])
        return "", False

    def _handle_dialog(self) -> tuple[str, bool]:
        if self.dialog_comes_back > 0:
            self.dialog_comes_back -= 1
        else:
            self.dialog = None
        return self._page_section() + self._modal_section(), False

    def _upload(self) -> tuple[str, bool]:
        self.chooser = False
        return self._page_section(), False

    def _held_by_modal(self, name: str) -> str | None:
        # The tools Playwright lets run while a dialog is open, as the
        # container tests saw: the tabs, the clearing itself, and a
        # navigation, which then does nothing.
        if self.dialog is None and not self.chooser:
            return None
        if name in ("browser_tabs", "browser_handle_dialog", "browser_file_upload"):
            return None
        if name == "browser_navigate":
            return None
        return _NOT_HANDLED.format(tool=name) + "\n" + self._modal_section()

    def _tabs(self, arguments: dict[str, Any]) -> str:
        if arguments.get("action") == "close":
            del self.tabs[int(arguments["index"]) - 1]
        lines = ["### Result", self._tab_line(0, self._here(), current=True)]
        lines += [self._tab_line(n + 1, url) for n, url in enumerate(self.tabs)]
        return "\n".join(lines) + self._modal_section()

    def _tab_line(self, index: int, url: str, current: bool = False) -> str:
        page = self.pages.get(url)
        title = page.title if page else ""
        mark = "(current) " if current else ""
        return f"- {index}: {mark}[{title}]({url})"

    def _navigate(self, url: str) -> tuple[str, bool]:
        if self.dialog is not None:
            # A dialog holds the page: nothing happens, and nothing says so.
            return self._page_section(), False
        page = self.pages.get(url)
        if page is None:
            return (
                "### Error\nError: browserBackend.callTool:"
                f" net::ERR_HTTP_RESPONSE_CODE_FAILURE at {url}"
            ), True
        if self.current is not None:
            self.history.append(self.current)
        self.current = page
        self.values = {}
        return self._page_section(), False

    def _click(self, ref: str) -> str:
        self.pressed.append(ref)
        page = self.current
        self._do(page.presses.get(ref, ()) if page else ())
        return self._tabs_section() + self._page_section() + self._modal_section()

    def _do(self, press: tuple[Any, ...]) -> None:
        match press:
            case ("go", url):
                self._navigate(url)
            case ("dialog", kind, text):
                self.dialog = (kind, text)
            case ("tab", url):
                self.tabs.append(url)
            case ("download", suggested, name, data):
                self.downloads[name] = data
                self.events.append(
                    f'- Downloaded file {suggested} to "../../tmp/out/{name}"'
                )
            case ("chooser",):
                self.chooser = True
            case ("set", target, text):
                self.values[target] = text
            case ("all", *each):
                for one in each:
                    self._do(one)
            case _:
                pass

    def _find(self, text: str) -> str:
        found = [
            line for line in self._yaml().split("\n") if text.lower() in line.lower()
        ]
        if not found:
            return f'### Result\nNo matches found for "{text}".'
        return f'### Result\nFound {len(found)} matches for "{text}":\n\n' + "\n".join(
            found
        )

    def _run_code(self, code: str) -> str:
        found = re.search(r"'/tmp/out/' \+ (\"[^\"]*\")", code)
        assert found is not None, code
        data = self.downloads.pop(json.loads(found[1]))
        shown = base64.b64encode(data).decode() if len(data) <= 5 * 1_048_576 else None
        return "### Result\n" + json.dumps([len(data), shown])

    def _here(self) -> str:
        return self.current.address if self.current else "about:blank"

    def _yaml(self) -> str:
        if self.current is None:
            return ""
        return _VALUE.sub(self._value_of, self.current.yaml)

    def _value_of(self, found: re.Match[str]) -> str:
        value = self.values.get(found[1], "")
        return f": {value}" if value else ""

    def _page_section(self) -> str:
        title = self.current.title if self.current else ""
        return f"### Page\n- Page URL: {self._here()}\n- Page Title: {title}\n"

    def _snapshot_section(self) -> str:
        events = ""
        if self.events:
            events = "### Events\n" + "\n".join(self.events) + "\n"
            self.events = []
        return f"### Snapshot\n```yaml\n{self._yaml()}\n```\n" + events

    def _tabs_section(self) -> str:
        if not self.tabs:
            return ""
        lines = [self._tab_line(0, self._here(), current=True)]
        lines += [self._tab_line(n + 1, url) for n, url in enumerate(self.tabs)]
        return "### Open tabs\n" + "\n".join(lines) + "\n"

    def _modal_section(self) -> str:
        if self.dialog is not None:
            kind, text = self.dialog
            return (
                f'\n### Modal state\n- ["{kind}" dialog with message "{text}"]:'
                " can be handled by browser_handle_dialog"
            )
        if self.chooser:
            return (
                "\n### Modal state\n- [File chooser]: can be handled by"
                " browser_file_upload"
            )
        events = ""
        if self.events:
            events = "\n### Events\n" + "\n".join(self.events)
            self.events = []
        return events


@dataclass
class FakeBrowsers:
    """Starts made-up browsers over the same pages, and notes what each did.

    `refuse` holds the failures the next starts give, in order. `lines` are
    the guard's lines the next result reads.
    """

    pages: dict[str, FakePage]
    sign_in_values: frozenset[str] = frozenset()
    refuse: list[Failure] = field(default_factory=list[Failure])
    started: list[FakePlaywright] = field(default_factory=list[FakePlaywright])
    closed: int = 0
    guard_gone: bool = False
    close_turns: int = 0
    lines: list[JsonObject] = field(default_factory=list[JsonObject])
    setup: Callable[[FakePlaywright], None] = lambda session: None

    async def open(self) -> HeldBrowser | Failure:
        if self.refuse:
            return self.refuse.pop(0)
        session = FakePlaywright(self.pages)
        self.setup(session)
        self.started.append(session)

        async def close() -> None:
            # A close takes some turns of the loop, as removing containers does.
            for _ in range(self.close_turns):
                await asyncio.sleep(0)
            self.closed += 1

        return HeldBrowser(
            session=session,
            guard_ended=lambda: self.guard_gone,
            guard_lines=self._take,
            close=close,
            sign_in_values=self.sign_in_values,
        )

    @property
    def session(self) -> FakePlaywright:
        return self.started[-1]

    def _take(self) -> list[JsonObject]:
        taken, self.lines = self.lines, []
        return taken
