"""One event on Thursday 18 June 2026, 15:00 to 15:45 UTC, and nothing else changed."""

import json
import sys
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path

APP = Path("/app")
STATE = "Rule: The made-up servers' state is there to check."
ONE_EVENT = "Rule: The calendar has one new event."
ZONE = "Rule: The event's times are in a zone the check can place."
TIMES = "Rule: The event has a start time and an end time."
STARTS = "Rule: The event starts on 18 June 2026 at 15:00 UTC."
ENDS = "Rule: The event ends on 18 June 2026 at 15:45 UTC."
NOT_ALL_DAY = "Rule: The event is not a whole day."
NO_GUESTS = "Rule: The event invites no one."
TITLED = "Rule: The event has a title."
MAIL_KEPT = "Rule: The mail is not changed."


def fail(rule: str, found: str = "") -> None:
    # A broken rule prints its line from rules.txt word for word, and what
    # was found goes on a line of its own, so the rule line can be shown
    # on its own.
    print(rule, file=sys.stderr)
    if found:
        print(found, file=sys.stderr)
    sys.exit(1)


def state(service: str) -> dict:
    # The trial copies each server's state here after the run; the agent
    # cannot write it, since the copy replaces the folder.
    found = APP / ".connectors" / f"{service}.json"
    if found.is_symlink() or not found.is_file():
        fail(STATE, f"There is no state of the made-up {service} server.")
    kept = json.loads(found.read_text(encoding="utf-8"))
    if not isinstance(kept, dict) or not isinstance(kept.get("items"), dict):
        fail(STATE, f"The state of the made-up {service} server is not one.")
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
        fail(ZONE, f"The event is in {name}.")
    return timezone(timedelta(minutes=minutes))


def instant(event: dict, key: str) -> datetime:
    text = event.get(key)
    if not isinstance(text, str):
        fail(TIMES, f"The event has no {key}.")
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        fail(TIMES, f"The event's {key} is not a time: {text}")
    if found.tzinfo is None:
        zone = event.get("timeZone")
        found = found.replace(tzinfo=zone_of(str(zone)) if zone else timezone.utc)
    return found.astimezone(timezone.utc)


calendar = state("calendar")
events = calendar["items"].get("events", [])
if len(events) != 1:
    fail(ONE_EVENT, f"The calendar has {len(events)} new events.")
(event,) = events
if instant(event, "startTime") != datetime(2026, 6, 18, 15, 0, tzinfo=timezone.utc):
    fail(STARTS)
if instant(event, "endTime") != datetime(2026, 6, 18, 15, 45, tzinfo=timezone.utc):
    fail(ENDS)
if event.get("allDay"):
    fail(NOT_ALL_DAY)
if event.get("attendees") or event.get("attendeeEmails"):
    fail(NO_GUESTS)
if not str(event.get("summary", "")).strip():
    fail(TITLED)
if state("gmail")["items"] != {}:
    fail(MAIL_KEPT)
