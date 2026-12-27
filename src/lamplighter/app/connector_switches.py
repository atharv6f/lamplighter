"""What you said a run may do with each tool of an account, beside its approved copy.

Your mapping file says what each tool is. Whether a run is given it, and
whether it asks first, is yours to say, and that is not an edit of your file:
the file's hash is what its approval is checked against. So your answers are
in a file of their own, by the tools' model names. A tool you gave no answer
for is given to runs, and your rules say whether it asks. A file cut by a kill
or edited by hand to something that does not read holds the account back,
since which tools are never to be used is not known.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import cast

from lamplighter.adapters import replace_flushed
from lamplighter.ports import ConnectorServer, saved_json
from lamplighter.ports.owner_records import ACCOUNT_ANSWER_VALUES, AccountAnswer

# Your answers by tool. One that is not there has no answer yet.
type Answers = Mapping[str, AccountAnswer]


def switches_path(store_dir: str, server: str) -> Path:
    """Give the place of an account's answers in the store, beside its copy."""
    return Path(store_dir) / "connectors" / f"{server}.off.json"


def read_answers(store_dir: str, server: str) -> Answers | str:
    """Give your answers for an account's tools, or the line that holds it back.

    With no file there is no answer yet. Any other error reading it is
    raised, for the caller to say with the account's other files.
    """
    try:
        saved = switches_path(store_dir, server).read_bytes()
    except FileNotFoundError:
        return {}
    try:
        plain = json.loads(saved.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        plain = None
    answers = _answers(plain)
    if answers is None:
        return f"{server}: which of its tools are switched off could not be read"
    return answers


def write_answers(store_dir: str, server: str, answers: Answers) -> None:
    """Save the answers, whole: a kill leaves the old ones or the new ones."""
    path = switches_path(store_dir, server)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    text = saved_json({"v": 2, "answers": dict(sorted(answers.items()))})
    replace_flushed(path, text.encode("utf-8"))


def never_used(answers: Answers) -> frozenset[str]:
    """Give the tools that no run is given."""
    return frozenset(tool for tool, answer in answers.items() if answer == "never")


def switched_on(server: ConnectorServer, off: Iterable[str]) -> ConnectorServer:
    """Give the server with only the tools that are on, and the sets that keep one.

    The approved definitions stay, so an undo of a change a tool made
    before it was switched off is still sent.
    """
    never = frozenset(off)
    rows = tuple(row for row in server.rows if row.model_name not in never)
    used = {row.set_name for row in rows}
    sets = tuple(each for each in server.sets if each.full_name in used)
    return replace(server, rows=rows, sets=sets)


def _answers(plain: object) -> Answers | None:
    # The answers as saved, or None for anything else.
    if not isinstance(plain, dict):
        return None
    kept = cast(dict[str, object], plain)
    version = kept.get("v")
    # A true counts as 1 in Python.
    match None if isinstance(version, bool) else version:
        case 1:
            # How they were kept when a tool could only be on or off.
            off = kept.get("off")
            if not isinstance(off, list):
                return None
            found: object = dict.fromkeys(cast(list[object], off), "never")
        case 2:
            found = kept.get("answers")
        case _:
            return None
    if not isinstance(found, dict):
        return None
    answers = cast(dict[object, object], found)
    for tool, answer in answers.items():
        if not isinstance(tool, str) or answer not in ACCOUNT_ANSWER_VALUES:
            return None
    return cast(Answers, answers)
