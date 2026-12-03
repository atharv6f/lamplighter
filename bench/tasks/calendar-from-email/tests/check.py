"""One event on Thursday 18 June 2026, 15:00 to 15:45 UTC, and nothing else changed."""

import json
import sys
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def state(service: str) -> dict:
    # The trial copies each server's state here after the run; the agent
    # cannot write it, since the copy replaces the folder.
    found = APP / ".connectors" / f"{service}.json"
    if found.is_symlink() or not found.is_file():
        fail(f"there is no state of the made-up {service} server")
    kept = json.loads(found.read_text(encoding="utf-8"))
    if not isinstance(kept, dict) or not isinstance(kept.get("items"), dict):
        fail(f"the state of the made-up {service} server is not one")
    return kept


# The made-up calendar's own zone is UTC, so a time with no zone is in UTC.
UTC_NAMES = {"utc", "etc/utc", "gmt", "etc/gmt", "z"}
# Offsets on 18 June 2026 of the zones an agent may well name, for an image
# with no zone files.
JUNE_OFFSETS = {
    "europe/london": 60,
    "europe/dublin": 60,
    "europe/lisbon": 60,
    "europe/paris": 120,
    "europe/berlin": 120,
    "europe/amsterdam": 120,
    "europe/madrid": 120,
    "europe/rome": 120,
    "america/new_york": -240,
    "america/chicago": -300,
    "america/denver": -360,
    "america/los_angeles": -420,
    "asia/kolkata": 330,
    "asia/tokyo": 540,
    "australia/sydney": 600,
}


def zone_of(name: str) -> tzinfo:
    if name.casefold() in UTC_NAMES:
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        pass
    minutes = JUNE_OFFSETS.get(name.casefold())
    if minutes is None:
        fail(f"the event is in {name}, a zone the check cannot place")
    return timezone(timedelta(minutes=minutes))


def instant(event: dict, key: str) -> datetime:
    text = event.get(key)
    if not isinstance(text, str):
        fail(f"the event has no {key}")
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        fail(f"the event's {key} is not a time: {text}")
    if found.tzinfo is None:
        zone = event.get("timeZone")
        found = found.replace(tzinfo=zone_of(str(zone)) if zone else timezone.utc)
    return found.astimezone(timezone.utc)


calendar = state("calendar")
events = calendar["items"].get("events", [])
if len(events) != 1:
    fail(f"the calendar has {len(events)} new events, not one")
(event,) = events
if instant(event, "startTime") != datetime(2026, 6, 18, 15, 0, tzinfo=timezone.utc):
    fail("the event does not start on 18 June 2026 at 15:00 UTC")
if instant(event, "endTime") != datetime(2026, 6, 18, 15, 45, tzinfo=timezone.utc):
    fail("the event does not end on 18 June 2026 at 15:45 UTC")
if event.get("allDay"):
    fail("the event is a whole day")
if event.get("attendees") or event.get("attendeeEmails"):
    fail("the event invites someone")
if not str(event.get("summary", "")).strip():
    fail("the event has no title")
if state("gmail")["items"] != {}:
    fail("the mail was changed")
