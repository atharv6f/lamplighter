"""The tools of a connector you switched off, kept beside its approved copy.

Your mapping file says what each tool is. Whether a run is given it is
yours to switch, and a switch is not an edit of your file: the file's
hash is what its approval is checked against. So the tools switched off
are a list of their model names in a file of their own. A tool not on the
list is on. A file cut by a kill or edited by hand to something that does
not read holds the server back, since which tools are off is not known.
"""

import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import cast

from lamplighter.adapters import replace_flushed
from lamplighter.ports import ConnectorServer, saved_json

_KEYS = frozenset({"v", "off"})


def switches_path(store_dir: str, server: str) -> Path:
    """Give the place of a server's switches in the store, beside its copy."""
    return Path(store_dir) / "connectors" / f"{server}.off.json"


def read_switched_off(store_dir: str, server: str) -> frozenset[str] | str:
    """Give the model names of the tools switched off, or the line that holds it back.

    With no file, every tool is on. Any other error reading it is
    raised, for the caller to say with the server's other files.
    """
    try:
        saved = switches_path(store_dir, server).read_bytes()
    except FileNotFoundError:
        return frozenset()
    try:
        plain = json.loads(saved.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        plain = None
    off = _names(plain)
    if off is None:
        return f"{server}: which of its tools are switched off could not be read"
    return off


def write_switched_off(store_dir: str, server: str, off: Iterable[str]) -> None:
    """Save the tools switched off, whole: a kill leaves the old list or the new one."""
    path = switches_path(store_dir, server)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    text = saved_json({"v": 1, "off": sorted(set(off))})
    replace_flushed(path, text.encode("utf-8"))


def switched_on(server: ConnectorServer, off: frozenset[str]) -> ConnectorServer:
    """Give the server with only the tools that are on, and the sets that keep one.

    The approved definitions stay, so an undo of a change a tool made
    before it was switched off is still sent.
    """
    rows = tuple(row for row in server.rows if row.model_name not in off)
    used = {row.set_name for row in rows}
    sets = tuple(each for each in server.sets if each.full_name in used)
    return replace(server, rows=rows, sets=sets)


def _names(plain: object) -> frozenset[str] | None:
    # The list as saved, or None for anything else.
    if not isinstance(plain, dict) or plain.keys() != _KEYS:
        return None
    saved = cast(dict[str, object], plain)
    version, off = saved["v"], saved["off"]
    if type(version) is not int or version != 1 or not isinstance(off, list):
        return None
    names = cast(list[object], off)
    if not all(isinstance(name, str) for name in names):
        return None
    return frozenset(cast(list[str], names))
