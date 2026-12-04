"""One tick of the clock: which reminders came due since the last one."""

from datetime import datetime
from zoneinfo import ZoneInfo

from . import rules, store


def tick(state: dict, now: datetime) -> list[str]:
    zone = ZoneInfo(state["zone"])
    if state["last_tick"] is None:
        state["last_tick"] = store.write_instant(now)
        return []
    # The rules speak of wall-clock times, so the tick works in them.
    last_local = store.parse_instant(state["last_tick"]).astimezone(zone).replace(tzinfo=None)
    now_local = now.astimezone(zone).replace(tzinfo=None)
    due = []
    for reminder in state["reminders"]:
        for when in rules.due_times(reminder["rule"], last_local, now_local):
            due.append((when, reminder["id"], reminder["text"]))
    due.sort()
    state["last_tick"] = store.write_instant(now)
    label = now.astimezone(zone).tzname()
    return [f"{when:%Y-%m-%d %H:%M} {label}  #{number} {text}" for when, number, text in due]
