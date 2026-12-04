#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
NOW = datetime(2027, 3, 26, 12, 0, tzinfo=LONDON)
DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def moment(key, value):
    if "VALUE=DATE" in key:
        return datetime.combine(date.fromisoformat(value), time(), LONDON)
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=LONDON)


def events(text):
    for block in text.split("BEGIN:VEVENT")[1:]:
        fields = {}
        for line in block.splitlines():
            key, _, value = line.partition(":")
            fields.setdefault(key.split(";")[0], []).append((key, value))
        start = moment(*fields["DTSTART"][0])
        end = moment(*fields["DTEND"][0])
        skipped = {moment(*e) for e in fields.get("EXDATE", [])}
        rule = dict(p.split("=") for p in fields["RRULE"][0][1].split(";")) if "RRULE" in fields else None
        if rule is None:
            yield start, end
            continue
        until = moment("", rule["UNTIL"]) if "UNTIL" in rule else NOW + timedelta(days=60)
        days = {DAYS.index(d) for d in rule["BYDAY"].split(",")}
        # Repeats keep the clock time of the zone they were written in.
        zone = start.tzinfo
        day = start.date()
        while datetime.combine(day, start.timetz()) <= until:
            if day.weekday() in days:
                begin = datetime.combine(day, start.time(), zone)
                if begin >= start and begin not in skipped:
                    yield begin, begin + (end - start)
            day += timedelta(days=1)


busy = [e for path in sorted(Path("calendars").glob("*.ics")) for e in events(path.read_text())]
slot = NOW
while True:
    local = slot.astimezone(LONDON)
    finish = slot + timedelta(hours=1)
    in_hours = (local.weekday() < 5 and local.time() >= time(9)
                and finish.astimezone(LONDON).time() <= time(17)
                and finish.astimezone(LONDON).date() == local.date())
    if in_hours and not any(s < finish and slot < e for s, e in busy):
        break
    slot += timedelta(minutes=30)
Path("slot.txt").write_text(f"{slot.astimezone(LONDON):%Y-%m-%d %H:%M}\n")
PY
