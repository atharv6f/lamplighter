"""Reads the owner link's contract: one file for each area, joined into one schema.

`contract/owner_link/` holds what the Mac app and the service say to each other.
Each file there is one area, such as `jobs.json`, with its own calls and the
records, lists of values, reasons and events that belong to them. What several
areas use and none owns is in `shared.json`. So two changes to two areas change
two files.

A name belongs to one file. A name given twice, or a section no script reads,
stops the script.
"""

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

CONTRACT = Path(__file__).resolve().parent.parent / "contract" / "owner_link"

# The sections a file may have, each a table from a name to its body. All the
# areas' tables are joined.
TABLES = (
    "scalar",
    "enum",
    "record",
    "union",
    "capability",
    "reason",
    "method",
    "message",
    "event",
    "collection",
)
# What holds for the whole link, and stands in one file only.
WHOLE = ("protocol", "minor", "act_params", "read_result", "act_result")


def _each_name_once(pairs: Sequence[tuple[str, object]]) -> dict[str, object]:
    """Give the pairs as a table. JSON's own reader would keep the last of two."""
    table: dict[str, object] = {}
    for name, body in pairs:
        if name in table:
            raise SystemExit(f"{name} is in the contract twice")
        table[name] = body
    return table


def joined(texts: Iterable[str]) -> dict[str, Any]:
    """Give the schema that the areas' files make together, from their texts."""
    whole: dict[str, object] = {}
    tables: dict[str, list[tuple[str, object]]] = {name: [] for name in TABLES}
    for text in texts:
        area: dict[str, object] = json.loads(text, object_pairs_hook=_each_name_once)
        for section, body in area.items():
            if section in WHOLE:
                whole = _each_name_once([*whole.items(), (section, body)])
            elif section in tables and isinstance(body, dict):
                tables[section] += body.items()
            else:
                raise SystemExit(f"{section} is not a section of the contract")
    return whole | {name: _each_name_once(rows) for name, rows in tables.items()}


def read_contract() -> dict[str, Any]:
    """Give the whole contract, its areas in the order of their files' names."""
    files = sorted(CONTRACT.glob("*.json"))
    return joined(file.read_text(encoding="utf-8") for file in files)
