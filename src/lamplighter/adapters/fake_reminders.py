"""Reminders kept in memory. A Reminders for tests and for a trial service."""

from lamplighter.ports import Failure, Reminder


class FakeReminders:
    """Holds the reminders it was given, by their keys. Satisfies Reminders.

    A trial service takes it too, so nothing tried there reaches your own
    lists. While `failure` is set, every call gives it. `has_list_here`
    says whether there is a list that stays on this Mac.
    """

    def __init__(self) -> None:
        """Start with no reminder."""
        self.held: dict[str, Reminder] = {}
        self.failure: Failure | None = None
        self.has_list_here = True

    async def add(self, reminder: Reminder) -> Failure | None:
        """Keep the reminder, unless its key is there or no list may take it."""
        if self.failure is not None:
            return self.failure
        if reminder.stays_here and not self.has_list_here:
            return Failure(
                "denied", "none", "No list stays on this Mac.", "Reminders/fake"
            )
        self.held.setdefault(reminder.key, reminder)
        return None

    async def has(self, key: str) -> bool | Failure:
        """Say whether a reminder of this key is kept."""
        return self.failure or key in self.held

    async def remove(self, key: str) -> bool | Failure:
        """Drop the reminder of this key, and say whether there was one."""
        return self.failure or self.held.pop(key, None) is not None
