"""The undo recipe of a reminder: which one to remove, and what it says.

It has the form of a connector's undo, one call of a tool of a server, so the
undo carries it out as it does any other. No connector can take the server's
name: a connector's has no underscore.
"""

from dataclasses import dataclass
from typing import cast

from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.reminders import Reminder, RepeatEvery

REMINDERS_SERVER = "apple_reminders"
_REMOVE = "remove"


@dataclass(frozen=True, slots=True)
class ReminderSet:
    """A reminder that was set: its key, and what the undo's line says of it."""

    key: str
    title: str
    day: str | None
    time: str | None
    repeats: RepeatEvery | None


def remove_reminder(reminder: Reminder) -> JsonObject:
    """Give the recipe that removes the reminder again."""
    return {
        "kind": "compensate",
        "v": 1,
        "server": REMINDERS_SERVER,
        "tool": _REMOVE,
        "arguments": {
            "key": reminder.key,
            "title": reminder.title,
            "day": reminder.day,
            "time": reminder.time,
            "repeats": reminder.repeats,
        },
    }


def reminder_of(recipe: JsonObject) -> ReminderSet | None:
    """Give the reminder a recipe removes, or None for any other recipe."""
    if recipe.get("server") != REMINDERS_SERVER:
        return None
    given = recipe.get("arguments")
    if recipe.get("kind") != "compensate" or recipe.get("tool") != _REMOVE:
        raise ValueError("not a recipe of a reminder")
    if not isinstance(given, dict) or not isinstance(given.get("key"), str):
        raise ValueError("a reminder's recipe names no reminder")
    return ReminderSet(
        cast(str, given["key"]),
        cast(str, given["title"]),
        cast(str | None, given["day"]),
        cast(str | None, given["time"]),
        cast(RepeatEvery | None, given["repeats"]),
    )
