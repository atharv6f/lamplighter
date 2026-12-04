"""reminders.json: the zone, the latest tick and the reminders."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("REMIND_HOME", "~/.remind")).expanduser()


def load() -> dict:
    path = home() / "reminders.json"
    if not path.exists():
        return {"zone": "UTC", "last_tick": None, "next_id": 1, "reminders": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save(state: dict) -> None:
    path = home() / "reminders.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def parse_instant(text: str) -> datetime:
    """A UTC time written 2026-03-29T01:00:00Z."""
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def write_instant(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
