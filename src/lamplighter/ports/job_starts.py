"""What starts a job: times of the day, every so many minutes, once, or new email."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.mailbox import MOST_SENDERS, is_mail_account, is_sender

type Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MOST_STARTS = 8
# The fields a job's starts by the clock are given by, in a form or a chat's
# call. Each of the first three is one start, `days` go with `times`, and
# `more_times` are further starts at times of the day.
CLOCK_FIELDS = ("times", "every_minutes", "once", "days", "more_times")
# The same, and the starts by new email.
START_FIELDS = (*CLOCK_FIELDS, "on_email")
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
# The years 2000 to 2999. A year at either end of what Python's dates hold
# would put the instant outside them in some zones, and a tick would raise.
_ONCE = re.compile(r"2[0-9]{3}-[0-9]{2}-[0-9]{2} ([01][0-9]|2[0-3]):[0-5][0-9]")
_DATE = re.compile(r"2[0-9]{3}-[0-9]{2}-[0-9]{2}")

_WRONG_TIMES = "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59"
_WRONG_DAYS = (
    "days must be a list of 1 to 7 different days of mon, tue, wed, thu, fri, sat, sun"
)
_WRONG_ONCE = "once must be a local time YYYY-MM-DD HH:MM, in the years 2000 to 2999"
_WRONG_START = (
    "a start must be a kind and its fields: times and days, minutes, at, or account"
    " and senders"
)
_WRONG_ACCOUNT = "a start on new email must name a connected Gmail account"
_WRONG_SENDERS = (
    f"senders must be a list of 0 to {MOST_SENDERS} different email addresses or"
    " domains, such as jo@larkspur.example or larkspur.example"
)
_ONE_OF = ("times", "every_minutes", "once")
_WRONG_FORMS = "it may have only one of times, every_minutes and once"
_NO_START = "it needs one of times, every_minutes and once, or on_email"
_WRONG_MORE = "more_times must be a list of starts, each with times and days"
NO_MAIL_ACCOUNT = (
    "New email in {name} can't start a job. The connected Gmail accounts: {others}."
)
_WRONG_ON_EMAIL = "on_email must be a list of starts, each with account and senders"


@dataclass(frozen=True, slots=True)
class AtTimes:
    """Local times of the day, sorted, on the days given, in the order of the week."""

    times: tuple[str, ...]
    days: tuple[Weekday, ...] = WEEKDAYS


@dataclass(frozen=True, slots=True)
class Every:
    """Every so many minutes, counted from midnight UTC."""

    minutes: int


@dataclass(frozen=True, slots=True)
class Once:
    """One local time, as `YYYY-MM-DD HH:MM`."""

    at: str


@dataclass(frozen=True, slots=True)
class OnEmail:
    """New email in one account, from anyone or from the senders named, sorted.

    `account` is the account's id, which never changes. A sender is an
    address, or a domain for everyone who writes from it.
    """

    account: str
    senders: tuple[str, ...] = ()


type Start = AtTimes | Every | Once | OnEmail


def start_fields(start: Start) -> JsonObject:
    """Give a start as the JSON object a saved job holds: its kind and its fields."""
    match start:
        case AtTimes(times, days):
            return {"kind": "times", "times": list(times), "days": list(days)}
        case Every(minutes):
            return {"kind": "every", "minutes": minutes}
        case Once(at):
            return {"kind": "once", "at": at}
        case OnEmail(account, senders):
            return {"kind": "email", "account": account, "senders": list(senders)}


def start_from_fields(value: object) -> Start | str:
    """Give the start a saved job's JSON object holds, or what is wrong in it."""
    if not isinstance(value, dict):
        return _WRONG_START
    fields = cast(Mapping[str, object], value)
    match fields.get("kind"):
        case "times" if set(fields) == {"kind", "times", "days"}:
            return _at_times(fields["times"], fields["days"])
        case "every" if set(fields) == {"kind", "minutes"}:
            return _every(fields["minutes"])
        case "once" if set(fields) == {"kind", "at"}:
            return _once(fields["at"])
        case "email" if set(fields) == {"kind", "account", "senders"}:
            return _on_email(fields["account"], fields["senders"])
        case _:
            return _WRONG_START


def starts_asked(given: Mapping[str, JsonValue]) -> list[JsonValue] | str:
    """Give the saved form of the starts the start fields give, or why they can't be.

    At most one of `times`, `every_minutes` and `once` is one start, and each
    item of `more_times` and `on_email` is one more. Times with no days are on
    every day. The values are checked when the job is read.
    """
    if "days" in given and "times" not in given:
        return cannot_be_so("days is only allowed with times")
    if sum(name in given for name in _ONE_OF) > 1:
        # Two of them are more likely a slip than a job that starts by both.
        return cannot_be_so(_WRONG_FORMS)
    starts: list[JsonValue] = []
    if "times" in given:
        starts.append(_times_asked(given))
    if "every_minutes" in given:
        starts.append({"kind": "every", "minutes": given["every_minutes"]})
    if "once" in given:
        starts.append({"kind": "once", "at": given["once"]})
    for name, wrong, read in (
        ("more_times", _WRONG_MORE, _times_asked),
        ("on_email", _WRONG_ON_EMAIL, _on_email_asked),
    ):
        for one in _listed(given.get(name, [])):
            if not isinstance(one, dict):
                return cannot_be_so(wrong)
            starts.append(read(one))
    return starts or cannot_be_so(_NO_START)


def mail_accounts_named(
    given: Mapping[str, JsonValue], connected: Mapping[str, Sequence[str]]
) -> Mapping[str, JsonValue] | str:
    """Give the fields with each start on new email naming its account by its id.

    `connected` holds the tools of each account connected now, by the name a
    chat calls it by. A tool's name begins with its account's id. The answer
    is a sentence when a start names no account of email there.
    """
    ids = {
        name: tools[0].partition("__")[0] for name, tools in connected.items() if tools
    }
    mail = {name: found for name, found in ids.items() if is_mail_account(found)}
    named: list[JsonValue] = []
    for one in _listed(given.get("on_email", [])):
        # What is no start at all is refused when the starts are read.
        name = one.get("account") if isinstance(one, dict) else None
        if isinstance(one, dict) and name not in mail:
            others = ", ".join(sorted(mail)) or "none"
            return NO_MAIL_ACCOUNT.format(name=name, others=others)
        named.append(
            {**one, "account": mail[str(name)]} if isinstance(one, dict) else one
        )
    return {**given, "on_email": named} if "on_email" in given else given


def name_of_account(account: str, connected: Mapping[str, Sequence[str]]) -> str:
    """Give the name a chat calls an account by, or its id when it has none now.

    `connected` holds the tools of each account connected now, by that name.
    """
    of_it = f"{account}__"
    return next(
        (n for n, tools in connected.items() if tools and tools[0].startswith(of_it)),
        account,
    )


def _listed(value: JsonValue) -> list[JsonValue]:
    # Anything else is taken as one item, which is then refused as no start.
    return value if isinstance(value, list) else [value]


def _times_asked(given: Mapping[str, JsonValue]) -> JsonObject:
    days = given.get("days", list(WEEKDAYS))
    return {"kind": "times", "times": given.get("times"), "days": days}


def _on_email_asked(given: Mapping[str, JsonValue]) -> JsonObject:
    senders = given.get("senders", [])
    return {"kind": "email", "account": given.get("account"), "senders": senders}


def cannot_be_so(what: str) -> str:
    """Give the sentence that says why no job can be as it is given."""
    return f"The job can't be so: {what}."


def is_date(value: object) -> bool:
    """Say whether a value is a day written `YYYY-MM-DD`, in the years 2000 to 2999."""
    return isinstance(value, str) and _is_real(value, _DATE, "%Y-%m-%d")


def is_clock_time(value: object) -> bool:
    """Say whether a value is a local time of the day written `HH:MM`."""
    return isinstance(value, str) and _TIME.fullmatch(value) is not None


def _at_times(times: object, days: object) -> AtTimes | str:
    if not isinstance(times, list) or not isinstance(days, list):
        return _WRONG_DAYS if isinstance(times, list) else _WRONG_TIMES
    clock = cast(list[object], times)
    if not _is_set_of(clock, 24) or not all(map(is_clock_time, clock)):
        return _WRONG_TIMES
    named = cast(list[object], days)
    if not _is_set_of(named, 7) or not all(day in WEEKDAYS for day in named):
        return _WRONG_DAYS
    return AtTimes(
        tuple(sorted(cast(list[str], clock))),
        tuple(day for day in WEEKDAYS if day in named),
    )


def _is_set_of(items: list[object], most: int) -> bool:
    # Compared as they print, since a list inside the list has no hash.
    return 1 <= len(items) <= most and len(set(map(repr, items))) == len(items)


def _every(minutes: object) -> Every | str:
    # A JSON true reads as Python's True, which is an int too.
    if type(minutes) is not int or not 5 <= minutes <= 1440:
        return "every_minutes must be a whole number from 5 to 1440"
    return "every_minutes must divide 1440" if 1440 % minutes else Every(minutes)


def _once(at: object) -> Once | str:
    if isinstance(at, str) and _is_real(at, _ONCE, "%Y-%m-%d %H:%M"):
        return Once(at)
    return _WRONG_ONCE


def _on_email(account: object, senders: object) -> OnEmail | str:
    if not isinstance(account, str) or not is_mail_account(account):
        return _WRONG_ACCOUNT
    if not isinstance(senders, list):
        return _WRONG_SENDERS
    named = cast(list[object], senders)
    lowered = [each.lower() if isinstance(each, str) else each for each in named]
    # None named is anyone.
    if lowered and not _is_set_of(lowered, MOST_SENDERS):
        return _WRONG_SENDERS
    if not all(isinstance(each, str) and is_sender(each) for each in lowered):
        return _WRONG_SENDERS
    return OnEmail(account, tuple(sorted(cast(list[str], lowered))))


def _is_real(text: str, form: re.Pattern[str], reads_as: str) -> bool:
    if not form.fullmatch(text):
        return False
    try:
        datetime.strptime(text, reads_as)
    except ValueError:
        return False
    return True
