"""The undo of a reminder: takes out the one that was set. A Compensator."""

from lamplighter.ports import (
    Compensated,
    Failure,
    JsonObject,
    Reminders,
    reminder_of,
)


class ReminderUndo:
    """Removes the reminder a recipe names. Satisfies Compensator.

    One you removed yourself is no failure: there is nothing left to undo.
    """

    def __init__(self, reminders: Reminders) -> None:
        """Remove reminders from `reminders`."""
        self._reminders = reminders

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Remove the reminder, and say whether it was still there."""
        reminder = reminder_of(recipe)
        if reminder is None:
            raise ValueError("not a recipe of a reminder")
        removed = await self._reminders.remove(reminder.key)
        if isinstance(removed, Failure):
            return removed
        text = "Taken out of Reminders." if removed else "It was gone already."
        return Compensated(is_error=False, text=text)
