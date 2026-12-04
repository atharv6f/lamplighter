"""The to-do items, kept in a JSON file that is the one true copy."""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

PRIORITIES = ("high", "medium", "low")


@dataclass
class Item:
    id: int
    title: str
    due: str | None
    priority: str
    done: bool


class Store:
    """Reads and writes the items in todos.json."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / "todos.json"

    def load(self) -> list[Item]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return [Item(**entry) for entry in raw["items"]]

    def save(self, items: list[Item]) -> None:
        body = {"items": [asdict(item) for item in items]}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, self.path)

    def next_id(self, items: list[Item]) -> int:
        return max((item.id for item in items), default=0) + 1
