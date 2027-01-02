"""What a chat's call asks a check to be: the fields both check tools take, read."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from html import unescape
from typing import cast

from lamplighter.core.job_state import ends_at
from lamplighter.core.watch_job import WatchPlan, job_of_watch
from lamplighter.ports import (
    MOST_NAME_CHARS,
    MOST_WATCH_WORDS,
    NIGHT_RULES,
    JsonObject,
    JsonValue,
    NightRule,
    ScheduledJob,
    Start,
    Topic,
    Until,
    Watch,
    Watched,
    is_mail_account,
    job_fields,
    job_from_fields,
    start_fields,
    start_from_fields,
    starts_asked,
)

NO_SUCH_MAIL = (
    "No email account named {name} is connected. The connected ones: {others}."
)
ONE_SOURCE = (
    "One check reads email or looks at pages, and never both. Set up a check for each."
)
NO_TIMES = "Say when it looks at the pages: times and days, or every_minutes."
END_PASSED = "Its last day, {day}, has passed, so it would never look."
TOO_LONG = (
    "This is {length} characters long, and {most} is the most: {text} Say it in fewer"
    " words, and keep what they asked for."
)
# No maxLength: a local server holds its model to one while it writes, so a longer text
# breaks off at the last letter, often with a stray sign. TOO_LONG tells it instead.
_WORDS = {"type": "string", "minLength": 1}
_SHORT = f"At most {MOST_WATCH_WORDS} characters."
_PERSON = "What the user calls it, such as Rosa or the passport office."
CHECK_NAME = {
    **_WORDS,
    "description": f"A few words, such as The lease. At most {MOST_NAME_CHARS}"
    " characters.",
}


def _named(name: str, address: str) -> JsonObject:
    return {
        "type": "object",
        "properties": {
            "name": {**_WORDS, "description": name},
            "address": {"type": "string", "description": address},
        },
        "required": ["name", "address"],
        "additionalProperties": False,
    }


_EMAIL: JsonObject = {
    "type": "object",
    "description": "To watch new email.",
    "properties": {
        "account": {
            "type": "string",
            "description": "The connected account, such as gmail.",
        },
        "senders": {
            "type": "array",
            "maxItems": 5,
            "description": "Only email from these, or [] for whoever writes. Find each"
            " address in their email or contacts, and never guess one.",
            "items": _named(
                _PERSON, "An address, or a domain such as larkspur.example."
            ),
        },
    },
    "additionalProperties": False,
}
_PAGES: JsonObject = {
    "type": "object",
    "description": "To watch web pages, at times with days or every_minutes.",
    "properties": {
        "pages": {
            "type": "array",
            "minItems": 1,
            "maxItems": 5,
            "items": _named("What the user calls it.", "The whole https:// address."),
        },
        "times": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Local HH:MM, such as 08:00.",
        },
        "days": {
            "type": "array",
            "items": {"type": "string"},
            "description": "mon, tue, wed, thu, fri, sat, sun.",
        },
        "every_minutes": {
            "type": "integer",
            "description": "Divides 1440, at least 5.",
        },
    },
    "additionalProperties": False,
}
# What a new check looks at, which has to be whole, and what a change may give of it.
NEW_SOURCE: JsonObject = {
    "email": {**_EMAIL, "required": ["account", "senders"]},
    "pages": {**_PAGES, "required": ["pages"]},
}
CHANGED_SOURCE: JsonObject = {"email": _EMAIL, "pages": _PAGES}
TELLING_FIELDS: JsonObject = {
    "tells": {
        "type": "array",
        "maxItems": 4,
        "description": (
            "What is worth telling, a few words each, such as the lease and repairs."
            " Keep each amount, place and name the user gave, such as a used desk in"
            " town under $90. [] when they want whatever is urgent in all their new"
            " email."
        ),
        "items": {
            "type": "object",
            "properties": {
                "about": {**_WORDS, "description": _SHORT},
                "at": {
                    "type": "string",
                    "description": (
                        "Local HH:MM to tell it at. Right away when left out."
                    ),
                },
            },
            "required": ["about"],
            "additionalProperties": False,
        },
    },
    "at_night": {
        "type": "string",
        "enum": list(NIGHT_RULES),
        "description": (
            "What it may tell from 10 PM to 7 AM. due_next_day when left out."
        ),
    },
    "until": {
        "type": "object",
        "description": (
            "What ends it: a last day, or what has to happen first. Left out for what"
            " comes again and again. A time away or a holiday ends on the day they are"
            " back: ask for that day if you can't find it."
        ),
        "properties": {
            "date": {"type": "string", "description": "YYYY-MM-DD, the last day."},
            "words": {
                **_WORDS,
                "description": f"Such as: the parcel is here. {_SHORT}",
            },
        },
        "additionalProperties": False,
    },
}


def plan_asked(
    arguments: JsonObject,
    before: WatchPlan | None,
    connected: Mapping[str, Sequence[str]],
) -> WatchPlan | str:
    """Give the check a call asks for, or a sentence that says why it can't be so.

    `before` is the check as it is, whose parts stay where the call gives none, or
    None for a new one. `connected` holds the tools of each account connected now, by
    the name a chat calls it.
    """
    email, pages = _object(arguments, "email"), _object(arguments, "pages")
    if email is not None and pages is not None:
        return ONE_SOURCE
    long = _too_long(arguments)
    if long is not None:
        return long
    watch = None if before is None else before.watch
    source = watch and (watch.account, watch.looks_at)
    if email is not None:
        source = _mail_source(email, source, connected)
    elif pages is not None:
        source = (None, _watched(pages, "pages", source))
    if source is None or isinstance(source, str):
        return source or "Say what it looks at: email or pages."
    looks_when = _looks_when(pages or {}, before)
    if isinstance(looks_when, str):
        return looks_when
    if source[0] is None and not looks_when:
        return NO_TIMES
    return WatchPlan(
        name=_name(arguments, before),
        watch=Watch(
            source[0], source[1], _tells(arguments, watch), _night(arguments, watch)
        ),
        looks_when=() if source[0] is not None else looks_when,
        until=_until(arguments, before),
        tools=connected,
    )


def words_given(arguments: JsonObject) -> JsonObject:
    """Give what a call wrote that you will read."""
    read = ("name", "tells", "until", "email", "pages")
    return {key: arguments[key] for key in read if key in arguments}


def _too_long(arguments: JsonObject) -> str | None:
    until = _object(arguments, "until") or {}
    tells = cast(list[JsonObject], arguments.get("tells", []))
    watched = [
        one
        for source, key in (("email", "senders"), ("pages", "pages"))
        for one in cast(
            list[JsonObject], (_object(arguments, source) or {}).get(key, [])
        )
    ]
    words = (
        *(one["about"] for one in tells),
        until.get("words", ""),
        *(one["name"] for one in watched),
    )
    limits = [(MOST_NAME_CHARS, _line(arguments.get("name", "")))]
    limits += [(MOST_WATCH_WORDS, _line(text)) for text in words]
    for most, text in limits:
        if len(text) > most:
            return TOO_LONG.format(length=len(text), most=most, text=text)
    return None


def checked_job(
    job: ScheduledJob, plan: WatchPlan, now: datetime
) -> ScheduledJob | str:
    """Give the job of a check, or why no such job can be saved."""
    made = job_of_watch(job, plan)
    found = job_from_fields(job_fields(made))
    if isinstance(found, str):
        return found
    last = ends_at(found)
    if last is not None and last <= now and found.until is not None:
        return END_PASSED.format(day=found.until.date)
    return found


type _Source = tuple[str | None, tuple[Watched, ...]]


def _mail_source(
    email: JsonObject, before: _Source | None, connected: Mapping[str, Sequence[str]]
) -> _Source | str:
    # A chat names an account as you do, and a check keeps the account's id, which
    # each of its tools' names begins with.
    ids = {name: each[0].partition("__")[0] for name, each in connected.items() if each}
    mail = {name: found for name, found in ids.items() if is_mail_account(found)}
    account = None if before is None else before[0]
    if "account" in email:
        account = mail.get(str(email["account"]))
    if account is None:
        named, others = email.get("account"), ", ".join(sorted(mail)) or "none"
        return NO_SUCH_MAIL.format(name=named or "that", others=others)
    same = before if before is not None and before[0] is not None else None
    return account, _watched(email, "senders", same)


def _watched(
    given: JsonObject, key: str, before: _Source | None
) -> tuple[Watched, ...]:
    if key not in given:
        return () if before is None else before[1]
    items = cast(list[JsonObject], given[key])
    return tuple(
        Watched(_line(one["name"]), str(one["address"]).strip()) for one in items
    )


def _looks_when(pages: JsonObject, before: WatchPlan | None) -> tuple[Start, ...] | str:
    # Days alone keep the times it has, as "only on weekdays" means.
    given: dict[str, JsonValue] = {k: v for k, v in pages.items() if k != "pages"}
    was = () if before is None else before.looks_when
    if not given:
        return was
    if set(given) in ({"days"}, {"times"}) and len(was) == 1:
        kept = start_fields(was[0])
        given = {key: kept[key] for key in ("times", "days") if key in kept} | given
    if "times" in given and "days" not in given:
        return NO_TIMES
    starts = starts_asked(given)
    if isinstance(starts, str):
        return starts
    made = [start_from_fields(one) for one in starts]
    wrong = next((one for one in made if isinstance(one, str)), None)
    return wrong or tuple(one for one in made if not isinstance(one, str))


def _tells(arguments: JsonObject, before: Watch | None) -> tuple[Topic, ...]:
    if "tells" not in arguments:
        return () if before is None else before.tells
    items = cast(list[JsonObject], arguments["tells"])
    return tuple(
        Topic(_line(one["about"]), None if not one.get("at") else str(one["at"]))
        for one in items
    )


def _night(arguments: JsonObject, before: Watch | None) -> NightRule:
    was: NightRule = "due_next_day" if before is None else before.at_night
    return cast(NightRule, arguments.get("at_night", was))


def _until(arguments: JsonObject, before: WatchPlan | None) -> Until | None:
    given = _object(arguments, "until")
    if given is None:
        return None if before is None else before.until
    # A model that means none may give an empty text.
    date, words = given.get("date"), given.get("words")
    until = Until(str(date) if date else None, _line(words) if words else None)
    return None if until == Until() else until


def _name(arguments: JsonObject, before: WatchPlan | None) -> str:
    if "name" in arguments:
        return _line(arguments["name"])
    return "" if before is None else before.name


def _object(arguments: JsonObject, key: str) -> JsonObject | None:
    value = arguments.get(key)
    return value if isinstance(value, dict) else None


def _line(text: JsonValue) -> str:
    # A model that read an email or a page may write its & as &amp;.
    return " ".join(unescape(str(text)).split())
