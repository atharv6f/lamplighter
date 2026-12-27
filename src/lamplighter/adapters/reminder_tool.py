"""The `set_reminder` tool: puts one reminder in your Reminders, with Undo.

A reminder is for what you do yourself. It needs no yes: it is one line in an
app of yours, nobody else sees it, and one press takes it out again.
"""

from collections.abc import Callable
from datetime import date, datetime
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.ports import (
    Clock,
    Failure,
    IdSource,
    JsonObject,
    Plan,
    Reminder,
    Reminders,
    RepeatEvery,
    ToolEntry,
    ToolResult,
    ToolSpec,
    remove_reminder,
)

SET_REMINDER = "set_reminder"
NO_ZONE = (
    "No time zone is set, and a reminder's time is read in it. The person sets it in"
    " Settings."
)
NO_TITLE = "Give what to remind the person of, in 1 to 200 characters on one line."
NOT_A_DAY = "Write day as YYYY-MM-DD, a day that exists."
NOT_A_TIME = "Write time as HH:MM, from 00:00 to 23:59."
NEEDS_A_DAY = "A time or a repeat needs a day. Give day as well."
PAST = "{when} is over. It is {now} now. Give a time that is still to come."
_MOST_TITLE_CHARS = 200
_OUTPUT_CAP = 1_000
_PROBE_KIND = "reminder_set"
_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "title": {
            "type": "string",
            "description": "What to do, as the person would write it, such as Call"
            " the dentist.",
        },
        "day": {
            "type": "string",
            "description": "YYYY-MM-DD. Leave it out when they named no time.",
        },
        "time": {
            "type": "string",
            "description": "HH:MM, local. Leave it out for the whole day.",
        },
        "repeats": {
            "type": "string",
            "enum": ["day", "week", "month", "year"],
            "description": "Only when they want it again and again: every day, week,"
            " month or year from day on.",
        },
        "their_words_for_when": {
            "type": "string",
            "description": "The words that say when, copied from what they wrote or"
            " what you read, such as tomorrow at half past 12. Needed with day.",
        },
    },
    "required": ["title"],
    "additionalProperties": False,
}
_SPEC = ToolSpec(
    SET_REMINDER,
    "Put a reminder in the person's Reminders app, for something they do themselves."
    " It rings there at its time. For work you do on your own later, set up a job"
    " instead. It needs no yes, and they can undo it under your reply.",
    _SCHEMA,
)


class ReminderTool:
    """The one tool that sets a reminder. Satisfies ToolProvider.

    `stays_here` is for private chats: their reminders go in no list that an
    account copies off this Mac. `zone` gives the zone a time is read in, as
    you set it now, and None means no zone is known.
    """

    def __init__(
        self,
        reminders: Reminders,
        stays_here: bool,
        zone: Callable[[], str | None],
        clock: Clock,
        ids: IdSource,
    ) -> None:
        """Set reminders in `reminders`."""
        self._reminders = reminders
        self._stays_here = stays_here
        self._zone = zone
        self._clock = clock
        self._ids = ids
        # The keys whose `apply` has not ended, which `check` can't answer for.
        self._applying: set[str] = set()

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that a call of ours takes back."""
        return (
            ToolEntry(
                _SPEC,
                "compensable",
                _OUTPUT_CAP,
                taints=False,
                # An account, such as iCloud, copies most lists elsewhere.
                outward=not self._stays_here,
                outside=False,
                seen_by_others=False,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give what the reminder says."""
        del name
        return str(arguments.get("title"))

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return _refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the reminder a key, by which it is found and removed again."""
        reminder = self._reminder_of(arguments, self._ids.new_id())
        if isinstance(reminder, str):
            return _refused(reminder)
        return Plan(
            target=self.target(name, arguments),
            probe={"kind": _PROBE_KIND, "v": 1, "key": reminder.key},
            undo=remove_reminder(reminder),
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Set the reminder, or say why it was not set."""
        del name, confirmed
        key = str((plan.probe or {})["key"])
        reminder = self._reminder_of(arguments, key)
        if isinstance(reminder, str):
            # Its time went by since it was planned.
            return _refused(reminder)
        self._applying.add(key)
        try:
            failed = await self._reminders.add(reminder)
        finally:
            self._applying.discard(key)
        if failed is not None:
            # What the person must do first is an answer for the model to pass on.
            return failed if failed.effect == "unknown" else _refused(failed.message)
        return ToolResult(
            f"Set in Reminders: {reminder.title}, {_when(reminder)}. The person sees"
            " it under your reply, with Undo.",
            is_error=False,
            effect="done",
        )

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's reminder is there, or None for another probe."""
        key = probe.get("key")
        if probe.get("kind") != _PROBE_KIND or not isinstance(key, str):
            return None
        if key in self._applying:
            return None
        found = await self._reminders.has(key)
        return None if isinstance(found, Failure) else found

    def _reminder_of(self, arguments: JsonObject, key: str) -> Reminder | str:
        # The reminder the call sets, or why it can't be one.
        zone = self._zone()
        if zone is None:
            return NO_ZONE
        # A model that means none may give an empty text.
        title = str(arguments.get("title")).strip()
        day, time, repeats = (
            str(arguments.get(name) or "").strip() or None
            for name in ("day", "time", "repeats")
        )
        if not 1 <= len(title) <= _MOST_TITLE_CHARS or not title.isprintable():
            return NO_TITLE
        reminder = Reminder(
            key,
            title,
            day,
            time,
            zone,
            cast(RepeatEvery | None, repeats),
            self._stays_here,
        )
        return self._wrong_time(reminder) or reminder

    def _wrong_time(self, reminder: Reminder) -> str | None:
        # Why the reminder's time can't be so, or None.
        if reminder.day is None:
            return NEEDS_A_DAY if reminder.time or reminder.repeats else None
        if _read(reminder.day, "%Y-%m-%d") is None:
            return NOT_A_DAY
        if reminder.time is not None and _read(reminder.time, "%H:%M") is None:
            return NOT_A_TIME
        # Compared as text, which both forms allow, so an hour that the clocks
        # skip or repeat needs no rule of its own.
        now = self._clock.now().astimezone(ZoneInfo(reminder.zone))
        asked = f"{reminder.day} {reminder.time or '23:59'}"
        if asked <= f"{now:%Y-%m-%d %H:%M}" and (
            reminder.time is not None or reminder.day < f"{now:%Y-%m-%d}"
        ):
            return PAST.format(when=_when(reminder), now=f"{now:%A %-d %B %Y, %H:%M}")
        return None


def _read(text: str, form: str) -> datetime | None:
    # `strptime` takes 2026-1-5 too, which would not compare as text.
    try:
        found = datetime.strptime(text, form)
    except ValueError:
        return None
    return found if found.strftime(form) == text else None


def _when(reminder: Reminder) -> str:
    # The day with its weekday, so a model that took the wrong one sees it.
    if reminder.day is None:
        return "with no time"
    when = f"{date.fromisoformat(reminder.day):%A %-d %B %Y}"
    if reminder.time is not None:
        when = f"{when} at {reminder.time}"
    return when if reminder.repeats is None else f"{when}, every {reminder.repeats}"


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none")
