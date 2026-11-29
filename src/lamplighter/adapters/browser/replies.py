"""What a reply of Playwright's says beside its snapshot, and what clears it.

Every reply is read for a dialog, a file chooser, more than one tab and a
download, so the provider can clear each before the page is read.

Playwright writes a dialog's text as the page gave it, lines and all, so
the whole dialog is cut out first, and then the snapshot's YAML. A header
then counts only in the order Playwright writes its sections, so no text
of the page can pass for one of them.
"""

import json
import posixpath
import re
from dataclasses import dataclass

from lamplighter.ports import JsonObject

# Playwright's own first line of the error, so an element's HTML that a
# call log quotes further down cannot pass for it.
_NOT_HANDLED_LINE = re.compile(
    r'Error: Tool "browser_[a-z_]+" does not handle the modal state\.'
)
OUTPUT_FOLDER = "/tmp/out"
_HEADER = "### "
# Playwright's sections, in the order it writes them.
_ORDER = (
    "Error",
    "Result",
    "Ran Playwright code",
    "Open tabs",
    "Page",
    "Modal state",
    "Snapshot",
    "Events",
    "Paused",
)
_DIALOG_START = re.compile(
    r'^- \["(?P<kind>[a-z]+)" dialog with message "', re.MULTILINE
)
_DIALOG_END = '"]: can be handled by browser_handle_dialog'
_FILE_CHOOSER = "- [File chooser]"
_TAB = re.compile(
    r"- (?P<index>[0-9]+): (?P<current>\(current\) )?\[(?P<rest>.*)\)"
    r"(?: \[crashed\])?"
)
_DOWNLOADED = re.compile(r'- Downloaded file (?P<name>.*) to "(?P<path>[^"]*)"')
_FILE_NAME = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9]+)?")
_FENCED = re.compile(r"```yaml\n.*?\n```", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Dialog:
    """A dialog the page holds open: its kind, such as alert, and its text."""

    kind: str
    text: str


@dataclass(frozen=True, slots=True)
class Tab:
    """One tab the browser holds, by its index, and whether it is the current one."""

    index: int
    title: str
    address: str
    current: bool


@dataclass(frozen=True, slots=True)
class Download:
    """A file the page made the browser save: the name it suggested, and where."""

    suggested: str
    path: str


@dataclass(frozen=True, slots=True)
class Reply:
    """What a reply says, beside its snapshot.

    `tabs` comes from `### Open tabs` or from `browser_tabs`'s `### Result`.
    `result` is the text of `### Result`, such as a find's matches or the
    value a piece of code gave. `error` is the text of `### Error`, and
    `not_handled` says that it is Playwright's answer that a dialog first
    has to be cleared: its own first line, with the dialog it names.
    """

    address: str
    title: str
    dialog: Dialog | None
    file_chooser: bool
    tabs: tuple[Tab, ...]
    downloads: tuple[Download, ...]
    result: str
    error: str
    not_handled: bool


@dataclass(frozen=True, slots=True)
class Clearing:
    """One call that clears what a reply showed, and the note the result gets."""

    tool: str
    arguments: JsonObject
    note: str


def read_reply(text: str) -> Reply:
    """Give what a reply's sections say, with its snapshot left out."""
    rest, dialog = without_dialog(text)
    sections = _sections(_FENCED.sub("", rest))
    page = sections.get("Page", "")
    modal = sections.get("Modal state", "")
    error = sections.get("Error", "").strip()
    return Reply(
        address=_after(page, "- Page URL: "),
        title=_after(page, "- Page Title: "),
        dialog=dialog,
        file_chooser=_FILE_CHOOSER in modal,
        tabs=_tabs(sections.get("Open tabs", "") + "\n" + sections.get("Result", "")),
        downloads=_downloads(sections.get("Events", "")),
        result=sections.get("Result", "").strip(),
        error=error,
        not_handled=_NOT_HANDLED_LINE.fullmatch(error.split("\n", 1)[0]) is not None
        and (dialog is not None or _FILE_CHOOSER in modal),
    )


def without_dialog(text: str) -> tuple[str, Dialog | None]:
    """Give a reply with its dialog cut out, and the dialog, or None.

    The dialog runs from the first line that starts one to the last end
    of one, so a dialog's text that holds another start or end only makes
    the dialog longer, and can never hide it.
    """
    start = _DIALOG_START.search(text)
    if start is None:
        return text, None
    end = text.rfind(_DIALOG_END)
    if end < start.end():
        return text, None
    dialog = Dialog(start["kind"], text[start.end() : end])
    return text[: start.start()] + text[end + len(_DIALOG_END) :], dialog


def clearings(reply: Reply) -> list[Clearing]:
    """Give the calls that clear what a reply shows, in the order they are sent.

    A dialog or a file chooser holds the page, so it is cleared alone and
    the tabs wait for the next reply. A `beforeunload` dialog is accepted,
    so the browser leaves the page it was asked to leave; any other is
    dismissed. Chromium gives a `beforeunload` dialog no text, so one with
    text was written by the page to pass for it, and is dismissed too.
    Every tab but the current one is closed, highest first, so no index
    moves before its turn.
    """
    if reply.dialog is not None:
        return [_dialog_clearing(reply.dialog)]
    if reply.file_chooser:
        # A file upload with no paths cancels the chooser.
        return [
            Clearing(
                "browser_file_upload", {}, "The page asked for a file. None was given."
            )
        ]
    others = sorted(
        (tab for tab in reply.tabs if not tab.current),
        key=lambda tab: tab.index,
        reverse=True,
    )
    return [
        Clearing(
            "browser_tabs",
            {"action": "close", "index": tab.index},
            f"The page opened a tab, which was closed: {tab.title} ({tab.address})",
        )
        for tab in others
    ]


def download_name(path: str) -> str | None:
    """Give the name of a downloaded file, or None when it must be dropped.

    The file must be directly in the output folder, and its name, which
    Playwright has already cut to letters, digits, `-` and one `.`, must
    still be only those. Playwright writes the path from its own folder,
    as `../../tmp/out/<name>`, so the `..` at its start are taken to reach
    the top: a name that is read back is only ever looked for in the
    output folder, whatever folder the path was written from.
    """
    folder, name = posixpath.split(posixpath.normpath(path))
    if _FILE_NAME.fullmatch(name) is None:
        return None
    if _from_the_top(folder) != OUTPUT_FOLDER:
        return None
    return name


def _sections(text: str) -> dict[str, str]:
    # Each header and the lines under it, up to the next. A header that is
    # not after the last one in Playwright's order is a line of the section.
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    last = -1
    for line in text.split("\n"):
        place = _place_in_order(line)
        if place > last:
            last = place
            current = sections.setdefault(_ORDER[place], [])
        elif current is not None:
            current.append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}


def _place_in_order(line: str) -> int:
    name = line[len(_HEADER) :] if line.startswith(_HEADER) else None
    return _ORDER.index(name) if name in _ORDER else -1


def _after(section: str, start: str) -> str:
    for line in section.split("\n"):
        if line.startswith(start):
            return line[len(start) :]
    return ""


def _dialog_clearing(dialog: Dialog) -> Clearing:
    if dialog.kind == "beforeunload" and not dialog.text:
        return Clearing(
            "browser_handle_dialog",
            {"accept": True},
            "The page asked before leaving. The browser left.",
        )
    shown = json.dumps(dialog.text, ensure_ascii=False)
    article = "an" if dialog.kind[0] in "aeiou" else "a"
    return Clearing(
        "browser_handle_dialog",
        {"accept": False},
        f"The page showed {article} {dialog.kind} dialog, which was dismissed: {shown}",
    )


def _tabs(lines: str) -> tuple[Tab, ...]:
    tabs: list[Tab] = []
    for line in lines.split("\n"):
        found = _TAB.fullmatch(line)
        if found is None:
            continue
        # The title is the page's text and may hold `](`, so the address
        # is read after the last one. Only the index and `(current)` are
        # acted on; the title and address go only into a note.
        title, _, address = found["rest"].rpartition("](")
        tabs.append(
            Tab(int(found["index"]), title, address, found["current"] is not None)
        )
    return tuple(tabs)


def _downloads(events: str) -> tuple[Download, ...]:
    found = (_DOWNLOADED.fullmatch(line) for line in events.split("\n"))
    return tuple(Download(m["name"], m["path"]) for m in found if m is not None)


def _from_the_top(folder: str) -> str:
    parts = [part for part in folder.split("/") if part not in ("", "..")]
    if folder.startswith("/") or folder.startswith(".."):
        return "/" + "/".join(parts)
    return folder
