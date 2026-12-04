"""One tick of the clock: which reminders came due since the last one."""

from datetime import datetime
from zoneinfo import ZoneInfo

from . import rules, store


def tick(state: dict, now: datetime) -> list[str]:
    zone = ZoneInfo(state["zone"])
    if state["last_tick"] is None:
        state["last_tick"] = store.write_instant(now)
        return []
    last = store.parse_instant(state["last_tick"])
    # A clock set back must not bring reminders round again.
    if now <= last:
        return []
    due = []
    for reminder in state["reminders"]:
        times = rules.due_times(reminder["rule"], zone, last, now)
        if times:
            due.append((times[-1], reminder["id"], reminder["text"], len(times) - 1))
    due.sort()
    state["last_tick"] = store.write_instant(now)
    lines = []
    for when, number, text, missed in due:
        local = when.astimezone(zone)
        note = f" ({missed} missed)" if missed else ""
        lines.append(f"{local:%Y-%m-%d %H:%M} {local.tzname()}  #{number} {text}{note}")
    return lines
