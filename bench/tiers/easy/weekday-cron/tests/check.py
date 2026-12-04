"""crontab.txt runs the command at 07:30 on weekdays and 09:00 on Saturdays only."""

import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

APP = Path("/app")
COMMAND = "/usr/local/bin/backup-photos"
# The check's own fixed time, and four years from it with a 29 February,
# so a schedule tied to some months or days of the month shows up.
NOW = datetime(2026, 1, 19)
DAYS = 4 * 365 + 1
NAMES = {
    3: ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
        "nov", "dec"],
    4: ["sun", "mon", "tue", "wed", "thu", "fri", "sat"],
}
# Each field's lowest and highest value, as cron counts them.
BOUNDS = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


def number(word: str, field: int) -> int:
    names = NAMES.get(field, [])
    if word.lower() in names:
        # Months count from 1, days of the week from 0.
        return names.index(word.lower()) + (1 if field == 3 else 0)
    if not word.isdigit():
        raise ValueError(word)
    return int(word)


def values(text: str, field: int) -> set[int]:
    low, high = BOUNDS[field]
    found: set[int] = set()
    for part in text.split(","):
        span, _, step_text = part.partition("/")
        step = int(step_text) if step_text else 1
        if span == "*":
            start, end = low, high
        elif "-" in span:
            start, end = (number(w, field) for w in span.split("-", 1))
        else:
            start = number(span, field)
            end = high if step_text else start
        if not low <= start <= end <= high or step < 1:
            raise ValueError(part)
        found |= set(range(start, end + 1, step))
    # Cron takes 7 for Sunday as well as 0.
    return {0 if field == 4 and v == 7 else v for v in found}


def fires(line: str) -> list[datetime]:
    words = line.split(None, 5)
    if len(words) != 6 or words[5].strip() != COMMAND:
        fail(f"this line is not five time fields and the command: {line}")
    try:
        sets = [values(words[i], i) for i in range(5)]
    except ValueError as error:
        fail(f"this line has a field cron would not read ({error}): {line}")
    # When both day fields are limited, cron runs on a day either matches.
    either = not words[2].startswith("*") and not words[4].startswith("*")
    found: list[datetime] = []
    for days in range(DAYS):
        day = NOW + timedelta(days=days)
        day_of_month = day.day in sets[2]
        day_of_week = (day.weekday() + 1) % 7 in sets[4]
        if day.month not in sets[3]:
            continue
        on_day = (day_of_month or day_of_week) if either else (
            day_of_month and day_of_week
        )
        if not on_day:
            continue
        found += [
            day.replace(hour=hour, minute=minute)
            for hour in sorted(sets[1])
            for minute in sorted(sets[0])
        ]
    return found


found: list[datetime] = []
for line in text("crontab.txt").splitlines():
    if line.strip() and not line.lstrip().startswith("#"):
        found += fires(line)
twice = sorted(time for time, runs in Counter(found).items() if runs > 1)
if twice:
    fail(f"crontab.txt runs the command twice at once, at {twice[:3]}")
expected = set()
for days in range(DAYS):
    day = NOW + timedelta(days=days)
    if day.weekday() < 5:
        expected.add(day.replace(hour=7, minute=30))
    elif day.weekday() == 5:
        expected.add(day.replace(hour=9))
if set(found) != expected:
    extra = sorted(set(found) - expected)[:3]
    missing = sorted(expected - set(found))[:3]
    fail(f"crontab.txt also runs at {extra} and misses {missing}")
