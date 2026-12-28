"""Finds the places where a page's script gets the day wrong.

A browser reads "2026-01-12" as midnight in UTC. Shown in the user's own time,
that is the day before in America, and the day in UTC is not always the user's.
"""

import re

_NOW = r"new Date\(\s*(?:Date\.now\(\)\s*)?\)"
# A day as a sheet gives it. What else is made into a date can hold a time, and
# is then rightly shown in the user's own.
_DAY = (
    r"new Date\(\s*(?:[\"'`]\d{4}-\d\d-\d\d[\"'`]|lamplighter\.today"
    r"|[\w$.\[\]]+\.(?:Day|Date)|[\w$.\[\]]+\[[\"'](?:Day|Date)[\"']\])\s*\)"
)
_NAMED = re.compile(
    rf"(?<![\w$.])([\w$]+)\s*=\s*(?:({_NOW})(?!\s*\.)|({_DAY})(?!\s*\.)|new Date\()"
)
_NAME = r"(?<![\w$.])([\w$]+)"
_IN_UTC = r"\s*\.\s*toISOString\b"
# With options that are named elsewhere, the zone may be among those.
_IN_OWN_TIME = (
    r"\s*\.\s*(?:toDateString\(|getDay\(|getDate\("
    r"|toLocaleDateString\((?![^)]{0,300}timeZone)"
    r"\s*(?:undefined|\[\]|[\"'][^\"']*[\"'])?\s*(?:,\s*\{[^}]{0,300}\}\s*)?\))"
)
_NOW_IN_UTC = re.compile(_NOW + _IN_UTC)
_NAME_IN_UTC = re.compile(_NAME + _IN_UTC)
_DAY_IN_OWN_TIME = re.compile(_DAY + _IN_OWN_TIME)
_NAME_IN_OWN_TIME = re.compile(_NAME + _IN_OWN_TIME)

_OTHER_DAY = "toISOString() gives the day in UTC. Use lamplighter.today."
_DAY_BEFORE = (
    "a day such as 2026-01-12 is midnight in UTC, so this can give the day before."
    ' Use getUTCDay() and getUTCDate(), and toLocaleDateString with timeZone: "UTC".'
)


class PageDays:
    """The names in a script that hold the time now, and those that hold a day."""

    def __init__(self, script: str) -> None:
        """Find the names that hold the same wherever they are given a date."""
        named = _NAMED.findall(script)
        self._now = {name for name, now, _ in named if now}
        self._now -= {name for name, now, _ in named if not now}
        self._days = {name for name, _, day in named if day}
        self._days -= {name for name, _, day in named if not day}

    def wrong_in(self, line: str) -> list[str]:
        """Give what is wrong with the days in one line of the script."""
        wrong: list[str] = []
        if _NOW_IN_UTC.search(line) or self._now & set(_NAME_IN_UTC.findall(line)):
            wrong.append(_OTHER_DAY)
        shown = set(_NAME_IN_OWN_TIME.findall(line))
        if _DAY_IN_OWN_TIME.search(line) or self._days & shown:
            wrong.append(_DAY_BEFORE)
        return wrong
