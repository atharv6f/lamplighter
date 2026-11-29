"""The bases kept in the screen's folder, each with the facts written beside it."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.ports import Failure, is_hash

_SOURCE = "screen bases"


@dataclass(frozen=True, slots=True)
class KeptBase:
    """A base kept as `bases/<weights_sha256>`: its name and the id of " yes"."""

    name: str
    weights_sha256: str
    yes_token_id: int


def kept_bases(home: Path) -> list[KeptBase] | Failure:
    """Give every base whose folder and facts are both there, by name.

    `base add` renames the folder in before it writes the facts, so a kill
    between the two leaves a folder with none: that base is not given
    until it is added again.
    """
    folder = home / "bases"
    if not folder.is_dir():
        return []
    found: list[KeptBase] = []
    for facts in sorted(folder.glob("*.json")):
        weights = facts.stem
        if not is_hash(weights) or not (folder / weights).is_dir():
            continue
        read = _read_facts(facts, weights)
        if isinstance(read, Failure):
            return read
        found.append(read)
    return sorted(found, key=lambda base: base.name)


def _read_facts(path: Path, weights: str) -> KeptBase | Failure:
    try:
        plain = cast(object, json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        return _failed(f"The facts of the base {weights} cannot be read: {error}.")
    facts = cast(dict[str, object], plain) if isinstance(plain, dict) else {}
    name, yes = facts.get("name"), facts.get("yes_token_id")
    if not isinstance(name, str) or type(yes) is not int:
        return _failed(f"The facts of the base {weights} have no name or yes id.")
    return KeptBase(name, weights, yes)


def _failed(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)
