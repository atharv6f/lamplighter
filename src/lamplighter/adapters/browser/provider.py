"""The browser's tools for one reader, over Playwright MCP in its container.

The provider offers its own seven tools, five when signed in, and calls
Playwright's tools itself, so each call has the class its effect needs: a
follow is a read, a press is a message. It keeps the latest snapshot, the
fields typed on the page, and the count of starts. A browser that has
stopped is reported once, by the call that finds it, and only
`browser_open` starts another.
"""

import asyncio
import base64
import binascii
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, cast

from lamplighter.adapters.browser import arguments as checks
from lamplighter.adapters.browser import entries
from lamplighter.adapters.browser.change_checks import (
    Typed,
    address_mismatch,
    page_values,
    press_mismatch,
    still_on_page,
    type_mismatch,
    typed_list,
)
from lamplighter.adapters.browser.entries import (
    OPEN,
    PRESS,
    TYPE,
    open_reader,
    signed_in_reader,
)
from lamplighter.adapters.browser.held_browser import HeldBrowser, OpenBrowser
from lamplighter.adapters.browser.page_parts import (
    DownloadText,
    Note,
    PageInput,
    cut,
    first_result,
    fitted_notes,
    fitted_text,
    later_result,
)
from lamplighter.adapters.browser.replies import (
    Download,
    Reply,
    clearings,
    download_name,
    read_reply,
)
from lamplighter.adapters.browser.result_text import (
    network_line,
    replace_values,
    typed_json,
)
from lamplighter.adapters.browser.settings import BrowserSettings, Site
from lamplighter.adapters.browser.snapshot import (
    Snapshot,
    follow_address,
    link_address,
    read_snapshot,
)
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    Clock,
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
)

SOURCE = "browser"
STATE_LOST = (
    "The browser stopped. Its tabs, its place on the page and everything typed"
    " are gone. Open an address with browser_open to start again."
)
LOST_AT_OPEN = (
    "The browser had stopped, so its tabs, its place on the page and everything"
    " typed are gone. A new browser was started."
)
NO_PAGE = "No page is open. Open an address with browser_open first."
NEVER_HELD = (
    " If pages were open before, the browser was started again and they are gone."
)
UNREADABLE = "The browser gave an answer this harness cannot read."
KEEPS_OPENING = "The page keeps opening dialogs or tabs."
LOOK_AGAIN = "Look again with browser_look."
# The most rounds of clearing dialogs and tabs after one reply.
MOST_ROUNDS = 5
MOST_ERROR_CHARS = 2_000
MOST_DOWNLOAD_BYTES = 5 * 1_048_576
TEXT_FILES = frozenset({"txt", "csv", "tsv", "json", "xml", "md", "html"})
FIND_RESULTS = 20
# What a change in each tool does, for its texts.
_DONE_WORD = {PRESS: "pressed", TYPE: "typed", OPEN: "opened"}
_DOING_WORD = {PRESS: "the press", TYPE: "the typing", OPEN: "the page's load"}
# Playwright's own tools that the provider calls.
_NAVIGATE = "browser_navigate"
_NAVIGATE_BACK = "browser_navigate_back"
_SNAPSHOT = "browser_snapshot"
_FIND = "browser_find"
_TYPE = "browser_type"
_CLICK = "browser_click"
_TABS = "browser_tabs"
_RUN_CODE = "browser_run_code_unsafe"
# Reads a download back and deletes it. The file's name goes in only as a
# JSON literal, and a file over the limit is not read at all.
_READ_BACK = (
    "async (page) => {{ const fs = page.constructor.constructor('return process')()"
    ".getBuiltinModule('fs'); const path = '/tmp/out/' + {name};"
    " const size = fs.statSync(path).size;"
    " const data = size <= {most} ? fs.readFileSync(path).toString('base64') : null;"
    " fs.rmSync(path); return [size, data]; }}"
)

type _Ended = ToolResult | Failure


@dataclass(frozen=True, slots=True)
class _Said:
    """One reply of Playwright's: its text, and whether it was an error."""

    text: str
    is_error: bool


@dataclass(slots=True)
class _Held:
    """The browser the provider holds, and what it keeps of the page.

    `snapshot` is the latest, and None after a call that was cut short.
    `parts` is the latest page as it was given, cut to fit, and `shown`
    its other lines then, so a later part fits with them. `typed` maps a
    ref to what was typed there.
    """

    browser: HeldBrowser
    ends_at: float
    snapshot: Snapshot | None = None
    parts: tuple[str, ...] = ()
    shown: PageInput | None = None
    typed: dict[str, Typed] = field(default_factory=dict[str, Typed])


class BrowserTools:
    """The browser's tools for one reader. Satisfies ToolProvider.

    The core runs one call at a time, so the provider holds no lock.
    """

    def __init__(
        self,
        settings: BrowserSettings,
        site: Site | None,
        open_browser: OpenBrowser,
        clock: Clock,
    ) -> None:
        """Serve a reader with this site, or the public web when it is None."""
        self._settings = settings
        self._site = site
        self._signed_in = site is not None and site.signed_in
        self._entries = (
            signed_in_reader(settings, site)
            if site is not None and self._signed_in
            else open_reader(settings, site)
        )
        self._classes = {entry.spec.name: entry.action_class for entry in self._entries}
        self._open_browser = open_browser
        self._clock = clock
        self._held: _Held | None = None
        self._starts = 0
        self._ever_held = False

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the entry of every tool, sorted by name."""
        return self._entries

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the one short text that names what this call touches."""
        return checks.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run a read, and give the page or why it could not."""
        refused = self._refusal(name, arguments, change=False)
        if refused is not None:
            return refused
        lost_note = await self._browser_steps(name)
        if isinstance(lost_note, _ENDED):
            return lost_note
        try:
            return await self._read(name, arguments, lost_note)
        except asyncio.CancelledError:
            self._drop_page()
            raise

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Check a change against the page as it is now, and give its plan."""
        refused = self._refusal(name, arguments, change=True)
        if refused is not None:
            return _nothing_done(refused)
        if name == OPEN:
            # A signed-in open is checked by its address alone, and touches
            # no browser before your yes is acted on.
            return Plan(target=self.target(name, arguments), probe=None, undo=None)
        lost = await self._browser_steps(name)
        if isinstance(lost, _ENDED):
            return _nothing_done(lost)
        try:
            mismatch = await self._change_mismatch(name, arguments)
        except asyncio.CancelledError:
            self._drop_page()
            raise
        if mismatch is not None:
            return mismatch
        return Plan(target=self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Check the change again on the page, then do it once."""
        del plan
        refused = self._refusal(name, arguments, change=True)
        if refused is not None:
            return _nothing_done(refused)
        lost_note = await self._browser_steps(name)
        if isinstance(lost_note, _ENDED):
            return _nothing_done(lost_note)
        try:
            return await self._change(name, arguments, lost_note)
        except asyncio.CancelledError:
            self._drop_page()
            raise

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: no probe can see whether a press reached a site."""
        del probe
        return None

    async def close(self) -> None:
        """Close the held browser's containers, if one is held."""
        await self._lose()

    # The steps every call has.

    def _refusal(
        self, name: str, arguments: JsonObject, *, change: bool
    ) -> ToolResult | Failure | None:
        action_class = self._classes.get(name)
        if action_class is None:
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"The browser has no tool {name}.",
                source=SOURCE,
            )
        if (action_class != "read") != change:
            how = "planned and applied" if change else "called as a read"
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"{name} is not {how}.",
                source=SOURCE,
            )
        problem = checks.problem(name, arguments, signed_in=self._signed_in)
        if problem is None and name == OPEN and self._site is not None:
            url = arguments.get("url")
            if isinstance(url, str):
                problem = checks.outside_site(url, self._site)
        if problem is not None:
            return self._error(problem)
        return None

    async def _browser_steps(self, name: str) -> str | _Ended:
        # Give the note an open starts with, "" when there is none, or the
        # result that ends the call.
        held = self._held
        if held is not None and self._has_stopped(held):
            await self._lose()
            if name == OPEN:
                return LOST_AT_OPEN
            return self._trouble(STATE_LOST)
        if self._held is None and name != OPEN:
            return self._error(NO_PAGE + ("" if self._ever_held else NEVER_HELD))
        return ""

    def _has_stopped(self, held: _Held) -> bool:
        return (
            held.browser.session.ended
            or held.browser.guard_ended()
            or self._clock.monotonic() >= held.ends_at
        )

    async def _lose(self) -> None:
        # Nothing of the browser is kept, so the loss is reported once.
        held, self._held = self._held, None
        if held is not None:
            await asyncio.shield(held.browser.close())

    async def _started(self) -> _Held | _Ended:
        if self._held is not None:
            return self._held
        if self._starts > self._settings.restarts:
            return self._trouble(
                f"The browser stopped {self._starts} times, so this reader cannot"
                " go on. Say so in your report."
            )
        # A failed start counts, so a Mac with Docker stopped does not try
        # the whole start again on every open.
        self._starts += 1
        opened = await self._open_browser()
        if isinstance(opened, Failure):
            return opened
        life = self._settings.life_minutes * 60
        self._held = _Held(opened, ends_at=self._clock.monotonic() + life)
        self._ever_held = True
        return self._held

    # Reads.

    async def _read(self, name: str, arguments: JsonObject, note: str) -> _Ended:
        match name:
            case entries.OPEN:
                return await self._open(str(arguments["url"]), note)
            case entries.FOLLOW:
                return await self._follow(str(arguments["ref"]))
            case entries.BACK:
                return await self._back()
            case entries.LOOK:
                part = arguments.get("part", 1)
                return await self._look(part if isinstance(part, int) else 1)
            case entries.FIND:
                return await self._find(str(arguments["text"]))
            case _:
                return await self._type(arguments)

    async def _open(self, url: str, first: str) -> _Ended:
        held = await self._started()
        if isinstance(held, _ENDED):
            return held
        notes: list[Note] = []
        cleared = await self._clear_dialog(notes)
        if cleared is not None:
            return cleared
        return await self._load(_NAVIGATE, {"url": url}, notes, first)

    async def _follow(self, ref: str) -> _Ended:
        held = self._held_now()
        snapshot = held.snapshot
        part = None if snapshot is None else snapshot.part(ref)
        if snapshot is None or part is None:
            return self._error(f"There is no {ref} on this page. {LOOK_AGAIN}")
        url = link_address(snapshot, ref)
        if url is None:
            return self._error(
                f"{ref} is a {part.role}, not a link to a page. Use browser_press"
                " for it."
            )
        address = follow_address(snapshot.address, url)
        if address is None:
            return self._error(
                f"{ref} does not lead to another page. Use browser_press for it."
            )
        if self._site is not None:
            outside = checks.outside_site(address, self._site)
            if outside is not None:
                return self._error(outside)
        notes: list[Note] = []
        cleared = await self._clear_dialog(notes)
        if cleared is not None:
            return cleared
        # A link is followed by opening its address, never by a click, so
        # no script of the page runs on the way.
        followed = f"Followed {ref} to {address}"
        return await self._load(_NAVIGATE, {"url": address}, notes, followed)

    async def _back(self) -> _Ended:
        notes: list[Note] = []
        cleared = await self._clear_dialog(notes)
        if cleared is not None:
            return cleared
        return await self._load(_NAVIGATE_BACK, {}, notes, "")

    async def _look(self, part: int) -> _Ended:
        held = self._held_now()
        if part == 1:
            return await self._page([], "")
        if held.snapshot is None or held.shown is None:
            return self._error(
                "The page was not kept. Use browser_look with no part to see it"
                " as it is now."
            )
        if part > len(held.parts):
            return self._error(f"The page has {len(held.parts)} parts.")
        shown = replace(held.shown, network=self._network())
        text = later_result(self._cap, self._values(), shown, held.parts, part)
        return ToolResult(text=text, is_error=False, effect="none")

    async def _find(self, text: str) -> _Ended:
        notes: list[Note] = []
        said = await self._read_action(
            _FIND, {"text": text, "maxResults": FIND_RESULTS}, notes
        )
        if isinstance(said, _ENDED):
            return said
        if said.is_error:
            return self._playwright_error(said)
        reply = read_reply(said.text)
        worked = await self._after_work(said, notes)
        if worked is not None:
            return worked
        snapshot = self._held_now().snapshot
        lines = [
            *(
                [f"Page: {snapshot.address}", f"Title: {snapshot.title}"]
                if snapshot
                else []
            ),
            fitted_notes(self._cap, self._values(), notes),
            reply.result,
            self._network(),
        ]
        text_out = "\n".join(line for line in lines if line)
        return ToolResult(
            text=fitted_text(self._cap, self._values(), text_out),
            is_error=False,
            effect="none",
        )

    async def _type(self, arguments: JsonObject) -> _Ended:
        held = self._held_now()
        ref, field_name = str(arguments["ref"]), str(arguments["field"])
        text = str(arguments["text"])
        if held.snapshot is None:
            return self._error(f"There is no {ref} on this page. {LOOK_AGAIN}")
        wrong = type_mismatch(held.snapshot, ref, field_name)
        if wrong is not None:
            return self._error(wrong)
        notes: list[Note] = []
        said = await self._read_action(_TYPE, _typing(ref, field_name, text), notes)
        if isinstance(said, _ENDED):
            return said
        if said.is_error:
            return self._playwright_error(said)
        held.typed[ref] = Typed(field_name, text)
        worked = await self._after_work(said, notes)
        if worked is not None:
            return worked
        return await self._page(notes, "")

    async def _load(
        self, tool: str, arguments: dict[str, Any], notes: list[Note], first: str
    ) -> _Ended:
        said = await self._read_action(tool, arguments, notes)
        if isinstance(said, _ENDED):
            return said
        if said.is_error:
            # The page may now be another one, or an error page of the
            # browser's, so no ref of the last one is used.
            self._drop_page()
            return self._playwright_error(said)
        worked = await self._after_work(said, notes)
        if worked is not None:
            return worked
        return await self._page(notes, first)

    # Changes.

    async def _change_mismatch(
        self, name: str, arguments: JsonObject
    ) -> ToolResult | Failure | None:
        # What keeps a press or a signed-in typing from going on, on a
        # fresh snapshot, or None. A dialog is left as it is.
        held = self._held_now()
        snapshot = await self._change_snapshot(name)
        if not isinstance(snapshot, Snapshot):
            return _nothing_done(snapshot)
        done = _DONE_WORD[name]
        if name == PRESS:
            wrong = press_mismatch(snapshot, held.typed, arguments)
            if wrong is None:
                return None
            values = page_values(snapshot, held.typed, str(arguments["ref"]))
            return self._error(
                f"Nothing was pressed: {wrong}. The page now holds {values}."
            )
        page = str(arguments["page"])
        ref, field_name = str(arguments["ref"]), str(arguments["field"])
        wrong = address_mismatch(snapshot, page)
        if wrong is not None:
            return self._error(f"Nothing was {done}: {wrong}.")
        wrong = type_mismatch(snapshot, ref, field_name)
        if wrong is not None:
            return self._error(f"Nothing was {done}: {wrong}")
        return None

    async def _change_snapshot(self, name: str) -> Snapshot | _Ended:
        seconds = (self._settings.action_ms + 2_000) / 1_000
        said = await self._send(_SNAPSHOT, {}, seconds)
        if isinstance(said, _ENDED):
            return said
        reply = read_reply(said.text)
        snapshot = read_snapshot(said.text)
        if reply.dialog is not None or reply.file_chooser or reply.not_handled:
            return self._error(
                f"Nothing was {_DONE_WORD[name]}: the page shows a dialog. Look at"
                " it again with browser_look."
            )
        if said.is_error or snapshot is None:
            return self._playwright_error(said)
        return snapshot

    async def _change(self, name: str, arguments: JsonObject, note: str) -> _Ended:
        if name == OPEN:
            held = await self._started()
            if isinstance(held, _ENDED):
                return _nothing_done(held)
            tabs = await self._send(_TABS, {"action": "list"}, self._seconds)
            if isinstance(tabs, _ENDED):
                return _nothing_done(tabs)
            if _holds_a_dialog(read_reply(tabs.text)):
                return self._error(
                    "Nothing was opened: the page shows a dialog. Look at it again"
                    " with browser_look."
                )
            action = (_NAVIGATE, {"url": str(arguments["url"])})
        else:
            mismatch = await self._change_mismatch(name, arguments)
            if mismatch is not None:
                return mismatch
            ref = str(arguments["ref"])
            if name == PRESS:
                action = (_CLICK, {"target": ref, "element": str(arguments["element"])})
            else:
                typing = _typing(ref, str(arguments["field"]), str(arguments["text"]))
                action = (_TYPE, typing)
        return await self._act(name, arguments, action, note)

    async def _act(
        self,
        name: str,
        arguments: JsonObject,
        action: tuple[str, dict[str, Any]],
        note: str,
    ) -> _Ended:
        # The one action of a change, sent once and never again.
        tool, tool_arguments = action
        reply = await self._held_now().browser.session.call_tool(
            tool, tool_arguments, self._seconds
        )
        if isinstance(reply, SessionFailure):
            return await self._action_failed(name, reply)
        said = _said(reply)
        if said is None:
            return _unknown(UNREADABLE)
        notes: list[Note] = []
        if read_reply(said.text).not_handled:
            # A dialog opened between the check and the action, so the
            # action was not carried out.
            worked = await self._after_work(said, notes)
            if worked is not None:
                return _nothing_done(worked)
            lines = (
                f"Nothing was {_DONE_WORD[name]}: a dialog opened first.",
                fitted_notes(self._cap, self._values(), notes),
            )
            return self._error("\n".join(line for line in lines if line))
        if said.is_error:
            # The action was sent, so it may have reached the site whatever
            # the browser answered: the result is an error with effect done.
            first = "\n".join(
                line
                for line in (
                    note,
                    f"The browser gave an error for {_DOING_WORD[name]}, which"
                    f" may still have reached the site: {self._error_text(said)}",
                )
                if line
            )
        else:
            first = note
            if name == TYPE:
                self._held_now().typed[str(arguments["ref"])] = Typed(
                    str(arguments["field"]), str(arguments["text"])
                )
        worked = await self._after_work(said, notes)
        if worked is None:
            worked = await self._page(notes, first)
        if said.is_error and isinstance(worked, ToolResult):
            worked = replace(worked, is_error=True)
        return _done(worked)

    async def _action_failed(self, name: str, failure: SessionFailure) -> Failure:
        if failure.kind in ("server_ended", "timed_out"):
            # An action that timed out may still run, so the browser is
            # closed and counted lost.
            await self._lose()
            return _unknown(
                f"The browser stopped during {_DOING_WORD[name]}, so whether it"
                f" reached the site is not known. {STATE_LOST}"
            )
        return _unknown(UNREADABLE)

    # Talking to Playwright.

    async def _send(
        self, tool: str, arguments: dict[str, Any], seconds: float
    ) -> _Said | _Ended:
        reply = await self._held_now().browser.session.call_tool(
            tool, arguments, seconds
        )
        if isinstance(reply, SessionFailure):
            return await self._session_failed(reply, seconds)
        said = _said(reply)
        if said is None:
            return Failure(
                kind="unavailable", effect="none", message=UNREADABLE, source=SOURCE
            )
        return said

    async def _session_failed(self, failure: SessionFailure, seconds: float) -> _Ended:
        match failure.kind:
            case "server_ended":
                await self._lose()
                return self._trouble(STATE_LOST)
            case "timed_out":
                # The session stays open, as it promises, but the page may
                # have moved on, so no ref of the last one is used.
                self._drop_page()
                return self._trouble(
                    f"The browser did not answer in {seconds:g} seconds, so the call"
                    " was cancelled."
                )
            case _:
                return Failure(
                    kind="unavailable", effect="none", message=UNREADABLE, source=SOURCE
                )

    async def _read_action(
        self, tool: str, arguments: dict[str, Any], notes: list[Note]
    ) -> _Said | _Ended:
        # A read's action is sent once more after a dialog that held it is
        # cleared, since it did nothing the first time.
        said = await self._send(tool, arguments, self._seconds)
        if isinstance(said, _ENDED) or not read_reply(said.text).not_handled:
            return said
        worked = await self._after_work(said, notes)
        if worked is not None:
            return worked
        return await self._send(tool, arguments, self._seconds)

    async def _clear_dialog(self, notes: list[Note]) -> _Ended | None:
        # A navigation does nothing, and says nothing, while a dialog is
        # open, so the tabs are listed first and what they show cleared.
        said = await self._send(_TABS, {"action": "list"}, self._seconds)
        if isinstance(said, _ENDED):
            return said
        return await self._after_work(said, notes)

    async def _after_work(self, said: _Said, notes: list[Note]) -> _Ended | None:
        # Clear what each reply shows, at most five rounds, reading back
        # the downloads of every reply on the way.
        for round_number in range(MOST_ROUNDS + 1):
            reply = read_reply(said.text)
            for download in reply.downloads:
                note = await self._read_back(download)
                if isinstance(note, _ENDED):
                    return note
                notes.append(note)
            todo = clearings(reply)
            if not todo:
                return None
            if round_number == MOST_ROUNDS:
                break
            for clearing in todo:
                sent = await self._send(
                    clearing.tool, dict(clearing.arguments), self._seconds
                )
                if isinstance(sent, _ENDED):
                    return sent
                notes.append(clearing.note)
                said = sent
        return self._trouble(KEEPS_OPENING)

    async def _read_back(self, download: Download) -> Note | _Ended:
        # The suggested name is the page's own text, so it is shown escaped
        # and cut, with values hidden first, and never put into code.
        shown = cut(
            json.dumps(self._hidden(download.suggested), ensure_ascii=False), 200
        )
        name = download_name(download.path)
        if name is None:
            return (
                f"Downloaded {shown}. Its file was not where a download goes, so"
                " it was dropped."
            )
        code = _READ_BACK.format(name=json.dumps(name), most=MOST_DOWNLOAD_BYTES)
        said = await self._send(_RUN_CODE, {"code": code}, self._seconds)
        if isinstance(said, _ENDED):
            return said
        read = (
            _read_back_answer(read_reply(said.text).result)
            if not said.is_error
            else None
        )
        if read is None:
            return f"Downloaded {shown}. It could not be read back, so it was dropped."
        size, data = read
        text = _as_text(name, data)
        if text is None:
            return (
                f"Downloaded {shown}, {size} bytes. It is not text, so it was dropped."
            )
        # It is fitted with the other notes, once they are all known.
        return DownloadText(f"Downloaded {shown}, {size} bytes", text)

    async def _page(self, notes: list[Note], first: str) -> _Ended:
        # Take the snapshot, keep it and its parts, and give part 1.
        said = await self._read_action(_SNAPSHOT, {}, notes)
        if isinstance(said, _ENDED):
            return said
        if said.is_error:
            return self._playwright_error(said)
        worked = await self._after_work(said, notes)
        if worked is not None:
            return worked
        snapshot = read_snapshot(said.text)
        if snapshot is None:
            return self._trouble(UNREADABLE)
        held = self._held_now()
        held.snapshot = snapshot
        held.typed = still_on_page(snapshot, held.typed)
        page = PageInput(
            first=first,
            address=snapshot.address,
            title=snapshot.title,
            notes=tuple(notes),
            yaml=snapshot.yaml,
            typed=typed_json(typed_list(held.typed)),
            network=self._network(),
        )
        fitted = first_result(self._cap, self._values(), page)
        held.parts = fitted.parts
        held.shown = replace(page, first="", notes=(), yaml="")
        return ToolResult(text=fitted.text, is_error=False, effect="none")

    # Small pieces.

    @property
    def _cap(self) -> int:
        return self._settings.result_cap_chars

    @property
    def _seconds(self) -> float:
        return self._settings.page_seconds + 15

    def _held_now(self) -> _Held:
        if self._held is None:
            raise ValueError("a browser is held once the browser steps have run")
        return self._held

    def _values(self) -> frozenset[str]:
        held = self._held
        return frozenset() if held is None else held.browser.sign_in_values

    def _network(self) -> str:
        held = self._held
        return "" if held is None else network_line(held.browser.guard_lines())

    def _drop_page(self) -> None:
        held = self._held
        if held is not None:
            held.snapshot = None
            held.parts = ()
            held.shown = None

    def _error(self, text: str) -> ToolResult:
        return ToolResult(
            text=fitted_text(self._cap, self._values(), text),
            is_error=True,
            effect="none",
        )

    def _trouble(self, text: str) -> ToolResult:
        # An error of the browser's or the page's, which says nothing against
        # how the call was written.
        return replace(self._error(text), refused=False)

    def _hidden(self, text: str) -> str:
        return replace_values(text, self._values())

    def _error_text(self, said: _Said) -> str:
        # Values are hidden before the cut, so no value cut in two is shown.
        return cut(self._hidden(said.text.strip()), MOST_ERROR_CHARS)

    def _playwright_error(self, said: _Said) -> ToolResult:
        network = self._network()
        text = self._error_text(said)
        return self._trouble(f"{text}\n{network}" if network else text)


_ENDED = (ToolResult, Failure)


def _said(reply: Mapping[str, Any]) -> _Said | None:
    content: object = reply.get("content")
    if not isinstance(content, list):
        return None
    texts: list[str] = []
    for part in cast(list[object], content):
        if isinstance(part, dict):
            said = cast(dict[str, object], part)
            if said.get("type") == "text":
                texts.append(str(said.get("text", "")))
    return _Said("".join(texts), reply.get("isError") is True)


def _typing(ref: str, field_name: str, text: str) -> dict[str, Any]:
    # It replaces what the field held, so the same text twice leaves the
    # page as once did.
    return {"target": ref, "element": field_name, "text": text, "submit": False}


def _holds_a_dialog(reply: Reply) -> bool:
    return reply.dialog is not None or reply.file_chooser


def _read_back_answer(result: str) -> tuple[int, str | None] | None:
    try:
        answer: object = json.loads(result)
    except ValueError:
        return None
    if not isinstance(answer, list):
        return None
    pair = cast(list[object], answer)
    if len(pair) != 2:
        return None
    size, data = pair
    if not isinstance(size, int) or not (data is None or isinstance(data, str)):
        return None
    return size, data


def _as_text(name: str, data: str | None) -> str | None:
    if data is None or name.rpartition(".")[2].lower() not in TEXT_FILES:
        return None
    try:
        return base64.b64decode(data, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None


def _nothing_done(result: ToolResult | Failure) -> ToolResult | Failure:
    # A change that ended before its action changed nothing.
    return replace(result, effect="none")


def _done(result: ToolResult | Failure) -> ToolResult | Failure:
    # Whatever followed the action, the action was sent.
    return replace(result, effect="done")


def _unknown(text: str) -> Failure:
    return Failure(kind="unavailable", effect="unknown", message=text, source=SOURCE)
