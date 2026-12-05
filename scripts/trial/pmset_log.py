"""The sleeps and wakes that `pmset -g log` shows, read from its lines.

Each line starts with its time and a domain padded to a column, such as
`2026-12-05 01:02:03 +0000 Sleep               \tEntering Sleep state due
to 'Software Sleep pid=812':...`. Only three domains matter here: `Sleep`,
`Wake` and `DarkWake`, a wake with the screen off that macOS makes for
maintenance. A domain such as `Wake Requests` is not one of them, so the
domain must be followed by its padding. The domain says the kind, not the
text: a full wake that follows a dark wake reads `DarkWake to FullWake
from ...` in the `Wake` domain.
"""

import re
from dataclasses import dataclass
from datetime import datetime

_LINE = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4})"
    r" (Sleep|Wake|DarkWake)(?: {2,}|\t)\s*(.*)$",
    re.MULTILINE,
)
_SLEEP_REASON = re.compile(r"due to '([^']*)'")
_WAKE_REASON = re.compile(r"due to (.*?)(?: Using |$)")
_PID = re.compile(r"pid=(\d+)")


@dataclass(frozen=True, slots=True)
class PowerLine:
    """One sleep or wake: its kind, time and reason, and the pid that asked."""

    kind: str
    at: datetime
    reason: str
    pid: int | None


@dataclass(frozen=True, slots=True)
class Slept:
    """A sleep, the full wake that ended it, and the dark wakes between."""

    sleep: PowerLine
    wake: PowerLine
    dark_wakes: int

    @property
    def seconds(self) -> float:
        """Give how long the Mac slept, from the two lines' times."""
        return (self.wake.at - self.sleep.at).total_seconds()


def power_lines(text: str, since: datetime) -> list[PowerLine]:
    """Give each sleep and wake at or after `since`, in the log's order."""
    lines: list[PowerLine] = []
    for found in _LINE.finditer(text):
        at = datetime.strptime(found.group(1), "%Y-%m-%d %H:%M:%S %z")
        kind, words = found.group(2), found.group(3).strip()
        if at < since:
            continue
        reason = (_SLEEP_REASON if kind == "Sleep" else _WAKE_REASON).search(words)
        pid = _PID.search(words)
        lines.append(
            PowerLine(
                kind,
                at,
                reason.group(1) if reason else "",
                int(pid.group(1)) if pid else None,
            )
        )
    return lines


def first_sleep(lines: list[PowerLine]) -> Slept | None:
    """Give the first sleep that a full wake ended, or None while none has."""
    sleep: PowerLine | None = None
    dark = 0
    for line in lines:
        if sleep is None:
            sleep = line if line.kind == "Sleep" else None
        elif line.kind == "DarkWake":
            dark += 1
        elif line.kind == "Wake":
            return Slept(sleep, line, dark)
    return None
