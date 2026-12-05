"""The service log's lines about polling Telegram, read back with their times.

The service writes `<time> <level> <logger>: <text>`, its time in the Mac's
own zone to the millisecond, such as `2026-12-05 01:02:03,456 WARNING
lamplighter.adapters.telegram.channel: Polling Telegram failed: ...`.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

FAILED = "Polling Telegram failed: "
_LINE = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) \S+ \S+: (.*)$", re.MULTILINE
)
_AGAIN = re.compile(
    r"^Polling Telegram works again\. Failed polls before it: (\d+)\."
    r" Telegram held the poll that worked for ([\d.]+) s\.$"
)


@dataclass(frozen=True, slots=True)
class PollFailed:
    """A poll that failed: when the service wrote so, and why, in its own words."""

    at: datetime
    why: str


@dataclass(frozen=True, slots=True)
class PollAgain:
    """A good poll after failed ones: when it was sent, and how many failed before."""

    sent_at: datetime
    failed_before: int


def poll_lines(
    text: str, zone: tzinfo, since: datetime
) -> list[PollFailed | PollAgain]:
    """Give each line about polling written at or after `since`, in order."""
    found: list[PollFailed | PollAgain] = []
    for line in _LINE.finditer(text):
        at = datetime.strptime(line.group(1), "%Y-%m-%d %H:%M:%S,%f").replace(
            tzinfo=zone
        )
        words = line.group(2)
        if at < since:
            continue
        if words.startswith(FAILED):
            found.append(PollFailed(at, words.removeprefix(FAILED)))
        elif again := _AGAIN.match(words):
            # The good poll was sent as long before its line as Telegram held it.
            sent_at = at - timedelta(seconds=float(again.group(2)))
            found.append(PollAgain(sent_at, int(again.group(1))))
    return found
