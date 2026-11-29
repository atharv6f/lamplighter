"""What a reply of Playwright's says beside its snapshot, and what clears it.

Every reply is read for a dialog, a file chooser, more than one tab and a
download, so the provider can clear each before the page is read. The
snapshot's own YAML is left out before any of it is read, so no text of
the page can pass for one of Playwright's own sections.
"""

import json
import posixpath
import re
from dataclasses import dataclass

from lamplighter.ports import JsonObject

NOT_HANDLED = "does not handle the modal state"
OUTPUT_FOLDER = "/tmp/out"
_HEADER = "### "
_DIALOG = re.compile(
    r'- \["(?P<kind>[a-z]+)" dialog with message "(?P<text>.*)"\]: can be handled'
    r" by browser_handle_dialog",
    re.DOTALL,
)
_FILE_CHOOSER = "- [File chooser]"
_TAB = re.compile(r"- (?P<index>[0-9]+): (?P<current>\(current\) )?\[(?P<rest>.*)\)")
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
    `error` is the text of `### Error`, and `not_handled` says that it is
    Playwright's answer that a dialog first has to be cleared.
    """

    address: str
    title: str
    dialog: Dialog | None
    file_chooser: bool
    tabs: tuple[Tab, ...]
    downloads: tuple[Download, ...]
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
    sections = _sections(_FENCED.sub("", text))
    page = sections.get("Page", "")
    modal = sections.get("Modal state", "")
    error = sections.get("Error", "").strip()
    return Reply(
        address=_after(page, "- Page URL: "),
        title=_after(page, "- Page Title: "),
        dialog=_dialog(modal),
        file_chooser=_FILE_CHOOSER in modal,
        tabs=_tabs(sections.get("Open tabs", "") + "\n" + sections.get("Result", "")),
        downloads=_downloads(sections.get("Events", "")),
        error=error,
        not_handled=NOT_HANDLED in error,
    )


def clearings(reply: Reply) -> list[Clearing]:
    """Give the calls that clear what a reply shows, in the order they are sent.

    A dialog or a file chooser holds the page, so it is cleared alone and
    the tabs wait for the next reply. A `beforeunload` dialog is accepted,
    so the browser leaves the page it was asked to leave; any other is
    dismissed. Every tab but the current one is closed, highest first, so
    no index moves before its turn.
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
    # Each `### <name>` header and the lines under it, up to the next.
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in text.split("\n"):
        if line.startswith(_HEADER):
            current = sections.setdefault(line[len(_HEADER) :].strip(), [])
        elif current is not None:
            current.append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}


def _after(section: str, start: str) -> str:
    for line in section.split("\n"):
        if line.startswith(start):
            return line[len(start) :]
    return ""


def _dialog(modal: str) -> Dialog | None:
    found = _DIALOG.search(modal)
    if found is None:
        return None
    return Dialog(found["kind"], found["text"])


def _dialog_clearing(dialog: Dialog) -> Clearing:
    if dialog.kind == "beforeunload":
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
